#!/usr/bin/env python3
"""Safe, zero-dependency release checker, updater, and rollback manager (agy_update.py).

Design guarantees (v1.6.0):
- Opt-in network checks only: background checks run ONLY if `[updates] check = true` in
  `~/.gemini/config/antigravity-cheaper/settings.toml` and `AGY_CHEAPER_NO_UPDATE_CHECK` is unset.
  Manual `agyc update` / `agyc update --check` explicitly queries GitHub Releases.
- Strictly HTTPS with host allowlist (`api.github.com`, `github.com`, `objects.githubusercontent.com`),
  24-hour cache (`update_check.json`) with HTTP `ETag` (`If-None-Match` -> 304 free), and 3s timeout.
- Pins installs to the exact release tag commit SHA (not branch `main` or mutable tag name).
- Never uses `shell=True`; always executes installer subprocesses with argument lists.
- Protects user state: backs up the installed plugin OUTSIDE `plugins/`, records rollback state,
  syncs the plugin with the NEW binary (`agyc install --sync-plugin-only --no-doctor`), runs
  `agyc doctor --json`, and rolls back automatically if Doctor reports any FAIL.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.metadata
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .agy_pricing import load_user_settings, save_user_settings

REPO_SLUG = "9mirx0r/Antigravity-cheaper"
REPO_HTTPS_URL = f"https://github.com/{REPO_SLUG}.git"
GITHUB_LATEST_RELEASE_URL = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
GITHUB_TAG_REF_URL_TMPL = f"https://api.github.com/repos/{REPO_SLUG}/git/ref/tags/{{tag}}"
GITHUB_TAG_OBJ_URL_TMPL = f"https://api.github.com/repos/{REPO_SLUG}/git/tags/{{sha}}"

ALLOWED_HOSTS = {"api.github.com", "github.com", "objects.githubusercontent.com"}
SEMVER_TAG_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
CACHE_TTL_SECONDS = 86_400  # 24 hours
DEFAULT_HTTP_TIMEOUT_S = 3.0
MAX_PLUGIN_BACKUPS = 2


def get_update_dir() -> Path:
    override = os.environ.get("AGY_CHEAPER_UPDATE_DIR")
    if override:
        return Path(override)
    return Path.home() / ".gemini" / "config" / "antigravity-cheaper"


def get_update_cache_path() -> Path:
    return get_update_dir() / "update_check.json"


def get_update_state_path() -> Path:
    return get_update_dir() / "update_state.json"


def get_update_lock_path() -> Path:
    return get_update_dir() / ".update.lock"


def get_update_log_path() -> Path:
    return get_update_dir() / "update.log"


def get_update_status_path() -> Path:
    return get_update_dir() / "update_job.json"


def parse_semver(tag_or_version: str) -> tuple[int, int, int] | None:
    """Parse strict `vX.Y.Z` or `X.Y.Z` into an integer tuple; returns None for prereleases/invalid."""
    m = SEMVER_TAG_RE.match((tag_or_version or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def compare_versions(current: str, candidate: str) -> int:
    """Return -1 if current < candidate, 0 if equal, 1 if current > candidate."""
    cur_t = parse_semver(current)
    cand_t = parse_semver(candidate)
    if cur_t is None or cand_t is None:
        raise ValueError(f"Invalid semantic version: current={current!r}, candidate={candidate!r}")
    if cur_t < cand_t:
        return -1
    if cur_t > cand_t:
        return 1
    return 0


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP downgrades or redirects outside the GitHub allowlist."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
            raise urllib.error.URLError(f"Blocked redirect to untrusted URL: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_get_json(
    url: str,
    *,
    etag: str | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT_S,
) -> tuple[int, dict[str, Any] | None, str | None]:
    """Perform an allowlisted HTTPS GET returning `(status_code, json_payload, new_etag)`."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ALLOWED_HOSTS:
        raise ValueError(f"Untrusted update URL blocked: {url}")

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "antigravity-cheaper-update-check",
    }
    if etag:
        headers["If-None-Match"] = etag

    req = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        _AllowlistedRedirectHandler(),
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200))
            new_etag = resp.headers.get("ETag")
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw.strip() else None
            return status, (data if isinstance(data, dict) else None), new_etag
    except urllib.error.HTTPError as exc:
        if exc.code == 304:
            return 304, None, etag
        raise


def _git_ls_remote_latest_tag(timeout: float = 5.0) -> tuple[str, str] | None:
    """Fallback tag discovery via `git ls-remote --tags` returning `(tag_name, commit_sha)`."""
    git_bin = shutil.which("git")
    if not git_bin:
        return None
    try:
        proc = subprocess.run(
            [git_bin, "ls-remote", "--tags", REPO_HTTPS_URL],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None

    direct: dict[str, str] = {}
    peeled: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) != 2:
            continue
        sha, ref = parts
        if not ref.startswith("refs/tags/"):
            continue
        tag = ref[len("refs/tags/") :]
        if tag.endswith("^{}"):
            base = tag[:-3]
            if parse_semver(base) is not None:
                peeled[base] = sha
        elif parse_semver(tag) is not None:
            direct[tag] = sha

    all_tags = set(direct) | set(peeled)
    if not all_tags:
        return None
    best_tag = max(all_tags, key=lambda t: parse_semver(t) or (0, 0, 0))
    return best_tag, peeled.get(best_tag, direct[best_tag])


def _read_cache(cache_path: Path) -> dict[str, Any]:
    if not cache_path.is_file():
        return {}
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _summarize_notes(body: str, max_chars: int = 240) -> str:
    """Extract a clean 1-2 line summary from GitHub release Markdown body."""
    if not body:
        return ""
    lines: list[str] = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("```"):
            continue
        s = re.sub(r"^\s*[-*]\s+", "", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        lines.append(s)
        if len(" · ".join(lines)) >= max_chars:
            break
    joined = " · ".join(lines)
    return joined[:max_chars].rstrip() + ("…" if len(joined) > max_chars else "")


def get_cached_update_status(cache_path: Path | None = None, current_version: str = __version__) -> dict[str, Any]:
    """Pure disk read of cached update status (ZERO network calls)."""
    cpath = cache_path or get_update_cache_path()
    cached = _read_cache(cpath)
    latest_ver = str(cached.get("latest_version") or "").lstrip("v")
    update_avail = False
    if latest_ver and parse_semver(latest_ver) and parse_semver(current_version):
        update_avail = compare_versions(current_version, latest_ver) < 0
    settings = load_user_settings()
    return {
        "current_version": current_version,
        "latest_version": latest_ver or current_version,
        "latest_tag": str(cached.get("latest_tag") or (f"v{latest_ver}" if latest_ver else f"v{current_version}")),
        "update_available": update_avail,
        "html_url": str(cached.get("html_url") or f"https://github.com/{REPO_SLUG}/releases"),
        "notes_summary": str(cached.get("notes_summary") or ""),
        "checked_at": cached.get("checked_at"),
        "source": cached.get("source") or "cache",
        "platform": sys.platform,
        "allow_dashboard_button": bool(settings.get("updates", {}).get("allow_dashboard_button", False)),
    }


def check_latest(
    *,
    force: bool = False,
    allow_network: bool | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT_S,
    cache_path: Path | None = None,
    current_version: str = __version__,
) -> dict[str, Any]:
    """Check for a newer stable GitHub Release with 24h caching, ETag 304 support, and opt-in guard."""
    cpath = cache_path or get_update_cache_path()
    cached = _read_cache(cpath)
    now_ts = time.time()

    # Check consent & opt-out env var
    env_disabled = str(os.environ.get("AGY_CHEAPER_NO_UPDATE_CHECK") or "").strip().lower() in ("1", "true", "yes")
    if allow_network is None:
        settings = load_user_settings()
        allow_network = bool(settings.get("updates", {}).get("check", False)) and not env_disabled
    elif env_disabled and not force:
        allow_network = False

    checked_epoch = float(cached.get("checked_epoch") or 0.0)
    cache_fresh = bool(cached.get("latest_version")) and (now_ts - checked_epoch) < CACHE_TTL_SECONDS
    if not allow_network or (cache_fresh and not force):
        res = get_cached_update_status(cache_path=cpath, current_version=current_version)
        res["network_used"] = False
        return res

    etag = cached.get("etag") if isinstance(cached.get("etag"), str) else None
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        status, data, new_etag = _http_get_json(GITHUB_LATEST_RELEASE_URL, etag=etag, timeout=timeout)
        if status == 304 and cached.get("latest_version"):
            cached["checked_epoch"] = now_ts
            cached["checked_at"] = now_iso
            _write_json_atomic(cpath, cached)
            res = get_cached_update_status(cache_path=cpath, current_version=current_version)
            res["network_used"] = True
            res["http_status"] = 304
            return res

        if isinstance(data, dict) and not data.get("draft") and not data.get("prerelease"):
            tag = str(data.get("tag_name") or "").strip()
            if parse_semver(tag) is not None:
                latest_ver = tag.lstrip("v")
                payload = {
                    "checked_epoch": now_ts,
                    "checked_at": now_iso,
                    "latest_tag": tag,
                    "latest_version": latest_ver,
                    "html_url": str(data.get("html_url") or f"https://github.com/{REPO_SLUG}/releases/tag/{tag}"),
                    "notes_summary": _summarize_notes(str(data.get("body") or "")),
                    "etag": new_etag,
                    "source": "github_api",
                }
                _write_json_atomic(cpath, payload)
                res = get_cached_update_status(cache_path=cpath, current_version=current_version)
                res["network_used"] = True
                res["http_status"] = status
                return res
    except Exception:
        # Fallback to git ls-remote when API fails or rate-limits
        git_res = _git_ls_remote_latest_tag(timeout=max(timeout, 5.0))
        if git_res is not None:
            tag, sha = git_res
            latest_ver = tag.lstrip("v")
            payload = {
                "checked_epoch": now_ts,
                "checked_at": now_iso,
                "latest_tag": tag,
                "latest_version": latest_ver,
                "commit_sha": sha,
                "html_url": f"https://github.com/{REPO_SLUG}/releases/tag/{tag}",
                "notes_summary": "",
                "etag": etag,
                "source": "git_ls_remote",
            }
            _write_json_atomic(cpath, payload)
            res = get_cached_update_status(cache_path=cpath, current_version=current_version)
            res["network_used"] = True
            return res

    res = get_cached_update_status(cache_path=cpath, current_version=current_version)
    res["network_used"] = False
    res["error"] = "Unable to reach GitHub Releases; showing cached status."
    return res


def resolve_tag_commit_sha(tag: str, timeout: float = 5.0) -> str | None:
    """Resolve a release tag (lightweight or annotated) to its exact 40-char commit SHA."""
    norm_tag = tag if tag.startswith("v") else f"v{tag}"
    if parse_semver(norm_tag) is None:
        return None
    try:
        _, ref_data, _ = _http_get_json(GITHUB_TAG_REF_URL_TMPL.format(tag=norm_tag), timeout=timeout)
        if isinstance(ref_data, dict):
            obj = ref_data.get("object")
            if isinstance(obj, dict):
                obj_type = obj.get("type")
                sha = str(obj.get("sha") or "")
                if obj_type == "commit" and len(sha) == 40:
                    return sha
                if obj_type == "tag" and len(sha) == 40:
                    _, tag_data, _ = _http_get_json(GITHUB_TAG_OBJ_URL_TMPL.format(sha=sha), timeout=timeout)
                    if isinstance(tag_data, dict):
                        inner = tag_data.get("object")
                        if isinstance(inner, dict) and len(str(inner.get("sha") or "")) == 40:
                            return str(inner["sha"])
    except Exception:
        pass

    # Fallback via `git ls-remote`
    git_bin = shutil.which("git")
    if git_bin:
        try:
            proc = subprocess.run(
                [git_bin, "ls-remote", "--tags", REPO_HTTPS_URL, f"refs/tags/{norm_tag}", f"refs/tags/{norm_tag}^{{}}"],
                capture_output=True,
                text=True,
                timeout=max(timeout, 5.0),
                check=False,
            )
            if proc.returncode == 0:
                direct_sha = None
                for line in proc.stdout.splitlines():
                    parts = line.strip().split()
                    if len(parts) == 2 and len(parts[0]) == 40:
                        if parts[1].endswith("^{}"):
                            return parts[0]
                        direct_sha = parts[0]
                return direct_sha
        except Exception:
            pass
    return None


def detect_install_method(
    dist: Any | None = None,
    prefix: Path | None = None,
) -> dict[str, Any]:
    """Inspect package metadata to determine how `antigravity-cheaper` was installed."""
    if dist is None:
        try:
            dist = importlib.metadata.distribution("antigravity-cheaper")
        except importlib.metadata.PackageNotFoundError:
            return {
                "method": "system_unknown",
                "extras": [],
                "commit_id": None,
                "editable": False,
                "source_path": None,
            }

    installer = (dist.read_text("INSTALLER") or "").strip().lower()
    direct_raw = dist.read_text("direct_url.json") or ""
    direct_info: dict[str, Any] = {}
    if direct_raw:
        try:
            parsed = json.loads(direct_raw)
            if isinstance(parsed, dict):
                direct_info = parsed
        except json.JSONDecodeError:
            pass

    dir_info = direct_info.get("dir_info") if isinstance(direct_info.get("dir_info"), dict) else {}
    vcs_info = direct_info.get("vcs_info") if isinstance(direct_info.get("vcs_info"), dict) else {}
    editable = bool(dir_info.get("editable", False))
    commit_id = str(vcs_info.get("commit_id") or "") or None
    source_url = str(direct_info.get("url") or "") or None

    # Detect installed extras (`tui` if textual is present)
    extras: list[str] = []
    try:
        importlib.metadata.distribution("textual")
        extras.append("tui")
    except importlib.metadata.PackageNotFoundError:
        pass

    sys_prefix = (prefix or Path(sys.prefix)).resolve()
    prefix_str = sys_prefix.as_posix().lower()

    if editable:
        method = "editable"
    elif installer == "uv" and ("/uv/tools/" in prefix_str or "\\uv\\tools\\" in str(sys_prefix).lower()):
        method = "uv_tool"
    elif "/pipx/venvs/" in prefix_str or "\\pipx\\venvs\\" in str(sys_prefix).lower():
        method = "pipx"
    elif sys_prefix != Path(getattr(sys, "base_prefix", sys.prefix)).resolve():
        method = "pip_venv"
    else:
        method = "system_unknown"

    return {
        "method": method,
        "installer": installer,
        "extras": extras,
        "commit_id": commit_id,
        "editable": editable,
        "source_url": source_url,
        "prefix": str(sys_prefix),
    }


def plan_update(
    target_ref: str,
    install_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build the exact argv command list (never shell=True) for updating to `target_ref` (commit SHA)."""
    info = install_info or detect_install_method()
    method = info["method"]
    extras = info.get("extras") or []
    extras_spec = f"[{','.join(extras)}]" if extras else ""
    pkg_spec = f"antigravity-cheaper{extras_spec} @ git+{REPO_HTTPS_URL}@{target_ref}"

    if method == "editable":
        return {
            "supported": False,
            "method": method,
            "command": [],
            "message": f"Editable dev install detected ({info.get('source_url') or 'local clone'}). Run `git pull` instead.",
        }
    if method == "uv_tool":
        uv_bin = shutil.which("uv") or "uv"
        return {
            "supported": True,
            "method": method,
            "command": [uv_bin, "tool", "install", "--reinstall", pkg_spec],
            "message": f"Will reinstall uv tool pinned to {target_ref[:12]}",
        }
    if method == "pipx":
        pipx_bin = shutil.which("pipx") or "pipx"
        return {
            "supported": True,
            "method": method,
            "command": [pipx_bin, "install", "--force", pkg_spec],
            "message": f"Will reinstall pipx package pinned to {target_ref[:12]}",
        }
    if method == "pip_venv":
        return {
            "supported": True,
            "method": method,
            "command": [sys.executable, "-m", "pip", "install", "--upgrade", pkg_spec],
            "message": f"Will upgrade active venv via pip pinned to {target_ref[:12]}",
        }
    return {
        "supported": False,
        "method": method,
        "command": [],
        "message": (
            "System Python or unknown install method detected. Upgrade manually with:\n"
            f'  uv tool install --reinstall "{pkg_spec}"\n  agyc install'
        ),
    }


@contextlib.contextmanager
def _update_lock(lock_path: Path, timeout_s: float = 10.0) -> Iterator[bool]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
    deadline = time.monotonic() + timeout_s
    acquired = False
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        yield acquired
    finally:
        if acquired:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def _backup_plugin_dir(plugin_dir: Path, version_label: str) -> Path | None:
    """Copy the installed plugin directory to `~/.gemini/config/antigravity-cheaper/backups/`."""
    if not plugin_dir.is_dir():
        return None
    backups_root = get_update_dir() / "backups"
    backups_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = backups_root / f"plugin-{version_label}-{stamp}"
    shutil.copytree(plugin_dir, dest, dirs_exist_ok=True)

    # Keep only the latest MAX_PLUGIN_BACKUPS backups
    existing = sorted(
        (d for d in backups_root.iterdir() if d.is_dir() and d.name.startswith("plugin-")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in existing[MAX_PLUGIN_BACKUPS:]:
        shutil.rmtree(stale, ignore_errors=True)
    return dest


def rollback(
    *,
    state_path: Path | None = None,
    plugin_dir: Path | None = None,
    runner: Any = subprocess.run,
) -> dict[str, Any]:
    """Restore the previously installed commit SHA and backed-up plugin directory."""
    spath = state_path or get_update_state_path()
    if not spath.is_file():
        return {"ok": False, "message": "No previous update state found to roll back to."}
    try:
        state = json.loads(spath.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "message": f"Cannot read rollback state: {exc}"}

    prev_sha = state.get("previous_commit_sha")
    prev_ver = state.get("previous_version", "unknown")
    backup_dir_str = state.get("plugin_backup_dir")
    install_info = state.get("install_info") or detect_install_method()

    reinstalled = False
    if prev_sha:
        plan = plan_update(str(prev_sha), install_info=install_info)
        if plan["supported"]:
            proc = runner(plan["command"], capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                return {
                    "ok": False,
                    "message": f"Rollback package install failed (rc={proc.returncode}): {proc.stderr.strip()}",
                }
            reinstalled = True

    restored_plugin = False
    target_plugin = plugin_dir or (Path.home() / ".gemini" / "config" / "plugins" / "antigravity-cheaper")
    if backup_dir_str and Path(backup_dir_str).is_dir():
        shutil.copytree(Path(backup_dir_str), target_plugin, dirs_exist_ok=True)
        restored_plugin = True

    return {
        "ok": reinstalled or restored_plugin,
        "previous_version": prev_ver,
        "reinstalled_package": reinstalled,
        "restored_plugin": restored_plugin,
        "message": f"Rolled back to v{prev_ver} (package={reinstalled}, plugin={restored_plugin}).",
    }


def apply_update(
    *,
    target_version: str | None = None,
    allow_downgrade: bool = False,
    plugin_dir: Path | None = None,
    install_info: dict[str, Any] | None = None,
    runner: Any = subprocess.run,
    current_version: str = __version__,
) -> dict[str, Any]:
    """Apply an update pinned to the release tag's commit SHA, sync plugin, verify doctor, rollback on fail."""
    with _update_lock(get_update_lock_path()) as locked:
        if not locked:
            return {"ok": False, "message": "Another update is already in progress."}

        if target_version:
            norm_tag = target_version if target_version.startswith("v") else f"v{target_version}"
            if parse_semver(norm_tag) is None:
                return {"ok": False, "message": f"Refusing non-stable / invalid target version: '{target_version}'."}
            target_ver = norm_tag.lstrip("v")
        else:
            status = check_latest(force=True, allow_network=True, current_version=current_version)
            if not status.get("update_available"):
                return {
                    "ok": True,
                    "updated": False,
                    "current_version": current_version,
                    "latest_version": status.get("latest_version", current_version),
                    "message": f"Already up to date (v{current_version}).",
                }
            norm_tag = str(status["latest_tag"])
            target_ver = str(status["latest_version"])

        cmp_val = compare_versions(current_version, target_ver)
        if cmp_val > 0 and not allow_downgrade:
            return {
                "ok": False,
                "message": (
                    f"Refusing downgrade from v{current_version} to v{target_ver}. "
                    "Use `agyc update --rollback` or pass explicit `--to`."
                ),
            }
        if cmp_val == 0 and not target_version:
            return {"ok": True, "updated": False, "message": f"Already running v{current_version}."}

        sha = resolve_tag_commit_sha(norm_tag)
        if not sha:
            return {"ok": False, "message": f"Could not resolve commit SHA for release tag '{norm_tag}'."}

        info = install_info or detect_install_method()
        plan = plan_update(sha, install_info=info)
        if not plan["supported"]:
            return {"ok": False, "method": plan["method"], "message": plan["message"]}

        # Save rollback state + plugin backup OUTSIDE ~/.gemini/config/plugins/
        target_plugin = plugin_dir or (Path.home() / ".gemini" / "config" / "plugins" / "antigravity-cheaper")
        backup_dir = _backup_plugin_dir(target_plugin, current_version)
        state_payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "previous_version": current_version,
            "previous_commit_sha": info.get("commit_id"),
            "target_version": target_ver,
            "target_tag": norm_tag,
            "target_commit_sha": sha,
            "install_info": info,
            "plugin_backup_dir": str(backup_dir) if backup_dir else None,
        }
        _write_json_atomic(get_update_state_path(), state_payload)

        # 1. Install pinned commit SHA (list of args, never shell=True)
        proc = runner(plan["command"], capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            err_hint = (proc.stderr or proc.stdout or "").strip()
            if sys.platform == "win32" and ("os error 5" in err_hint.lower() or "access is denied" in err_hint.lower()):
                err_hint += "\nHint: Close Antigravity Desktop App first so `agy-mcp-server.exe` is unlocked, then re-run `agyc update`."
            return {
                "ok": False,
                "updated": False,
                "message": f"Package upgrade failed (rc={proc.returncode}): {err_hint}",
            }

        # 2. Sync native plugin from the NEWLY installed binary (separate process)
        agyc_bin = shutil.which("agyc")
        sync_cmd = [agyc_bin, "install", "--sync-plugin-only", "--no-doctor"] if agyc_bin else [
            sys.executable, "-m", "antigravity_cheaper.cli", "install", "--sync-plugin-only", "--no-doctor"
        ]
        sync_proc = runner(sync_cmd, capture_output=True, text=True, check=False)
        if sync_proc.returncode != 0:
            rb = rollback(plugin_dir=target_plugin, runner=runner)
            return {
                "ok": False,
                "rolled_back": rb.get("ok", False),
                "message": f"Plugin sync failed (rc={sync_proc.returncode}); rollback status: {rb['message']}",
            }

        # 3. Verify with `agyc doctor --json` from the NEW binary; rollback automatically on FAIL
        doc_cmd = [agyc_bin, "doctor", "--json"] if agyc_bin else [
            sys.executable, "-m", "antigravity_cheaper.cli", "doctor", "--json"
        ]
        doc_proc = runner(doc_cmd, capture_output=True, text=True, check=False)
        doctor_failed = False
        if doc_proc.returncode != 0:
            doctor_failed = True
        else:
            try:
                rep = json.loads(doc_proc.stdout)
                if int(rep.get("counts", {}).get("fail", 0)) > 0:
                    doctor_failed = True
            except Exception:
                pass

        if doctor_failed:
            rb = rollback(plugin_dir=target_plugin, runner=runner)
            return {
                "ok": False,
                "rolled_back": rb.get("ok", False),
                "message": f"Post-update `agyc doctor` reported FAIL; rolled back automatically: {rb['message']}",
            }

        return {
            "ok": True,
            "updated": True,
            "previous_version": current_version,
            "target_version": target_ver,
            "target_commit_sha": sha,
            "message": (
                f"Updated Antigravity-Cheaper v{current_version} -> v{target_ver} ({sha[:12]}). "
                "Reload your Antigravity window to restart the MCP server on the new version."
            ),
        }


def read_update_job_status() -> dict[str, Any]:
    """Read detached update job progress and recent log tail (read-only, zero side effects)."""
    status_path = get_update_status_path()
    log_path = get_update_log_path()
    job: dict[str, Any] = {"state": "idle", "message": "", "log_tail": ""}
    if status_path.is_file():
        try:
            loaded = json.loads(status_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                job.update(loaded)
        except Exception:
            pass
    if log_path.is_file():
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            job["log_tail"] = "\n".join(lines[-20:])
        except OSError:
            pass
    return job


def start_detached_dashboard_update(
    target_version: str,
    *,
    platform_name: str | None = None,
    spawner: Any = subprocess.Popen,
) -> dict[str, Any]:
    """Launch a safeguarded detached `agyc update --yes --to vX.Y.Z` from the MCP App dashboard.

    Enforces:
    1. Explicit terminal opt-in in `settings.toml` (`allow_dashboard_button = true`).
    2. `target_version` MUST match the cached latest stable release (no arbitrary versions/downgrades).
    3. On Windows, returns a safe fallback instruction because the running MCP server locks its own `.exe`.
    """
    settings = load_user_settings()
    if not bool(settings.get("updates", {}).get("allow_dashboard_button", False)):
        return {
            "ok": False,
            "state": "disabled",
            "message": (
                "Dashboard update button is disabled by default. "
                "Enable it from your terminal with `agyc update --enable-button`, or run `agyc update` directly."
            ),
        }

    plat = platform_name or sys.platform
    if plat == "win32":
        return {
            "ok": False,
            "state": "windows_manual_required",
            "message": (
                "Windows locks running MCP server executables during in-place upgrades. "
                "Close Antigravity Desktop and run `agyc update` in your terminal."
            ),
        }

    cached = get_cached_update_status()
    norm_target = (target_version or "").strip().lstrip("v")
    cached_latest = str(cached.get("latest_version") or "").lstrip("v")
    if not cached.get("update_available") or not norm_target or norm_target != cached_latest:
        return {
            "ok": False,
            "state": "rejected",
            "message": (
                f"Target version '{target_version}' does not match the cached latest release "
                f"(v{cached_latest or __version__})."
            ),
        }
    if parse_semver(norm_target) is None or compare_versions(__version__, norm_target) >= 0:
        return {
            "ok": False,
            "state": "rejected",
            "message": f"Refusing invalid or non-upgrade target version '{target_version}'.",
        }

    agyc_bin = shutil.which("agyc")
    cmd = [agyc_bin, "update", "--yes", "--to", f"v{norm_target}", "--from-dashboard"] if agyc_bin else [
        sys.executable, "-m", "antigravity_cheaper.cli", "update", "--yes", "--to", f"v{norm_target}", "--from-dashboard"
    ]
    log_path = get_update_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json_atomic(
        get_update_status_path(),
        {
            "state": "running",
            "target_version": norm_target,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "message": f"Updating to v{norm_target} in background...",
        },
    )
    with log_path.open("w", encoding="utf-8") as log_f:
        spawner(
            cmd,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return {
        "ok": True,
        "state": "running",
        "target_version": norm_target,
        "log_path": str(log_path),
        "message": f"Update to v{norm_target} started in background. Watch status and reload Antigravity when done.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check for new Antigravity-Cheaper releases, update safely to a release SHA, or rollback.",
        prog="agyc update",
    )
    parser.add_argument("--check", action="store_true", help="Only check GitHub Releases without modifying anything.")
    parser.add_argument("--yes", "-y", action="store_true", help="Skip interactive confirmation prompt.")
    parser.add_argument("--to", dest="target_version", default=None, help="Explicit stable release tag (e.g. v1.6.0).")
    parser.add_argument("--rollback", action="store_true", help="Roll back to the previous version and plugin backup.")
    parser.add_argument("--enable-checks", action="store_true", help="Enable daily background update checks in settings.toml.")
    parser.add_argument("--disable-checks", action="store_true", help="Disable background update checks in settings.toml.")
    parser.add_argument(
        "--enable-button",
        action="store_true",
        help="Opt in to running updates from the Token Guard dashboard button on macOS/Linux (settings.toml).",
    )
    parser.add_argument(
        "--disable-button",
        action="store_true",
        help="Disable the dashboard update button (reverts to copying `agyc update`).",
    )
    parser.add_argument("--from-dashboard", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)

    if args.enable_checks or args.disable_checks or args.enable_button or args.disable_button:
        settings = load_user_settings()
        if args.enable_checks or args.disable_checks:
            settings["updates"]["check"] = bool(args.enable_checks and not args.disable_checks)
        if args.enable_button or args.disable_button:
            settings["updates"]["allow_dashboard_button"] = bool(args.enable_button and not args.disable_button)
        spath = save_user_settings(settings)
        msg = (
            f"Updated settings in {spath}: "
            f"check={settings['updates']['check']}, "
            f"allow_dashboard_button={settings['updates']['allow_dashboard_button']}."
        )
        print(
            json.dumps({"ok": True, "settings_path": str(spath), **settings["updates"]}) if args.json else msg
        )
        return 0

    if args.rollback:
        res = rollback()
        print(json.dumps(res, indent=2) if args.json else res["message"])
        return 0 if res.get("ok") else 1

    if args.check:
        status = check_latest(force=True, allow_network=True)
        if args.json:
            print(json.dumps(status, indent=2))
        elif status.get("update_available"):
            print(f"Update available: v{status['latest_version']} (installed: v{status['current_version']})")
            print(f"Release notes:    {status['html_url']}")
            if status.get("notes_summary"):
                print(f"Summary:          {status['notes_summary']}")
            print("Run `agyc update` to upgrade safely.")
        else:
            print(f"Antigravity-Cheaper v{status['current_version']} is up to date.")
        return 0

    # Preview plan and confirm when interactive
    status = check_latest(force=True, allow_network=True)
    target = args.target_version
    if not target and not status.get("update_available"):
        msg = f"Antigravity-Cheaper v{__version__} is already up to date."
        print(json.dumps({"ok": True, "updated": False, "message": msg}) if args.json else msg)
        return 0

    if not args.yes and sys.stdin.isatty():
        ver_display = target or status.get("latest_tag", "")
        print(f"Current version: v{__version__}")
        print(f"Target release:  {ver_display}")
        if status.get("notes_summary"):
            print(f"Highlights:      {status['notes_summary']}")
        reply = input("Proceed with pinned SHA update + plugin sync + doctor verification? [y/N] ").strip().lower()
        if reply not in ("y", "yes", "s", "si"):
            print("Update cancelled.")
            return 0

    res = apply_update(target_version=target, allow_downgrade=(bool(target) and not args.from_dashboard))
    if args.from_dashboard:
        _write_json_atomic(
            get_update_status_path(),
            {
                "state": "completed" if res.get("ok") else "failed",
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "message": res.get("message", ""),
                "target_version": res.get("target_version", target or ""),
            },
        )
    print(json.dumps(res, indent=2) if args.json else res["message"])
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
