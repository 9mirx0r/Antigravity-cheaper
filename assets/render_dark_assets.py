"""High-DPI (2x supersampled) Dark Mode graphics & chart generator for Antigravity-Cheaper.

100% data-driven from `benchmarks/data/v1_1_benchmark_results.json` and `antigravity_cheaper.__version__`
(zero hardcoded metrics or host-specific font paths).

Generates:
  - assets/banner.png
  - assets/architecture.png
  - assets/benchmark_comparison.png (workload bars + 20-turn O(N^2) cumulative growth curve + cost/latency cards)
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from antigravity_cheaper import __version__  # noqa: E402

ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)
BENCH_JSON = ROOT / "benchmarks" / "data" / "v1_1_benchmark_results.json"

SCALE = 2  # Render at 2x resolution and downsample via LANCZOS for crisp anti-aliasing


def _s(v: float) -> int:
    return int(round(v * SCALE))


def _box(x1: float, y1: float, x2: float, y2: float) -> list[int]:
    return [_s(x1), _s(y1), _s(x2), _s(y2)]


def _find_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    scaled = _s(size)
    font_dirs: list[Path] = []
    win_dir = os.environ.get("WINDIR")
    if win_dir:
        font_dirs.append(Path(win_dir) / "Fonts")
    font_dirs.extend(
        [
            Path("/usr/share/fonts/truetype/dejavu"),
            Path("/usr/share/fonts/truetype/liberation"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
        ]
    )
    for name in candidates:
        for base in font_dirs:
            fp = base / name
            if fp.is_file():
                try:
                    return ImageFont.truetype(str(fp), scaled)
                except Exception:
                    continue
        try:
            return ImageFont.truetype(name, scaled)
        except Exception:
            continue
    return ImageFont.load_default()


MONO_BOLD = ["consolab.ttf", "DejaVuSansMono-Bold.ttf", "Menlo.ttc", "LiberationMono-Bold.ttf"]
MONO_REG = ["consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc", "LiberationMono-Regular.ttf"]
SANS_BOLD = ["segoeuib.ttf", "DejaVuSans-Bold.ttf", "SFNS.ttf", "LiberationSans-Bold.ttf"]
SANS_REG = ["segoeui.ttf", "DejaVuSans.ttf", "SFNS.ttf", "LiberationSans-Regular.ttf"]

FONT_MONO_LG = _find_font(MONO_BOLD, 22)
FONT_MONO_MD = _find_font(MONO_BOLD, 17)
FONT_MONO_SM = _find_font(MONO_REG, 14)
FONT_MONO_XS = _find_font(MONO_REG, 12)

FONT_SANS_XL = _find_font(SANS_BOLD, 46)
FONT_SANS_LG = _find_font(SANS_BOLD, 26)
FONT_SANS_MD = _find_font(SANS_BOLD, 19)
FONT_SANS_REG = _find_font(SANS_REG, 18)
FONT_SANS_SM = _find_font(SANS_REG, 14)
FONT_SANS_XS = _find_font(SANS_REG, 12)


def _load_bench() -> dict[str, Any]:
    if not BENCH_JSON.is_file():
        raise FileNotFoundError(
            f"{BENCH_JSON} not found. Run `uv run python benchmarks/run_efficiency_benchmark.py` first."
        )
    return json.loads(BENCH_JSON.read_text(encoding="utf-8"))


def _draw_subtle_grid(draw: ImageDraw.ImageDraw, w: int, h: int, step: int = 40) -> None:
    for x in range(step, w, step):
        draw.line([_s(x), _s(16), _s(x), _s(h - 16)], fill="#111720", width=1)
    for y in range(step, h, step):
        draw.line([_s(16), _s(y), _s(w - 16), _s(y)], fill="#111720", width=1)


def _draw_arrow(
    draw: ImageDraw.ImageDraw,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str = "#6e7681",
    width: float = 2.5,
    head_len: float = 9.0,
) -> None:
    p1 = (_s(x1), _s(y1))
    p2 = (_s(x2), _s(y2))
    draw.line([p1, p2], fill=color, width=_s(width))
    angle = math.atan2(y2 - y1, x2 - x1)
    left = (
        _s(x2 - head_len * math.cos(angle - math.pi / 6)),
        _s(y2 - head_len * math.sin(angle - math.pi / 6)),
    )
    right = (
        _s(x2 - head_len * math.cos(angle + math.pi / 6)),
        _s(y2 - head_len * math.sin(angle + math.pi / 6)),
    )
    draw.polygon([p2, left, right], fill=color)


def _save_crisp(img: Image.Image, target_w: int, target_h: int, out_path: Path) -> None:
    down = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    down.save(out_path, optimize=True)
    print(f"Rendered {out_path.relative_to(ROOT).as_posix()} ({out_path.stat().st_size / 1024:.1f} KB)")


def render_dark_banner(data: dict[str, Any]) -> None:
    w, h = 1200, 320
    img = Image.new("RGB", (_s(w), _s(h)), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    _draw_subtle_grid(draw, w, h, step=40)
    draw.rounded_rectangle(_box(12, 12, w - 12, h - 12), radius=_s(16), outline="#30363d", width=_s(2.5))

    # Top terminal header bar
    draw.rounded_rectangle(_box(28, 26, w - 28, 76), radius=_s(10), fill="#161b22", outline="#30363d", width=_s(1.5))
    draw.ellipse(_box(48, 41, 66, 59), fill="#f85149")
    draw.ellipse(_box(76, 41, 94, 59), fill="#d29922")
    draw.ellipse(_box(104, 41, 122, 59), fill="#2ea043")
    draw.text(
        (_s(144), _s(41)),
        f"antigravity-cheaper  /  v{__version__}  /  zero-dependency stdlib + uv",
        font=FONT_MONO_MD,
        fill="#8b949e",
    )

    # Right status badge inside header bar (centered)
    lat = data["runtime_latency_ms"]
    tot_delta = data["session_20_turns"]["deltas"]["total_tokens_pct"]
    badge_txt = f"20t Raw: {tot_delta:+.1f}%"
    draw.rounded_rectangle(_box(958, 35, 1152, 67), radius=_s(7), fill="#063b2a", outline="#238636", width=_s(1.5))
    bb = draw.textbbox((0, 0), badge_txt, font=FONT_MONO_SM)
    bw = (bb[2] - bb[0]) / SCALE
    bh = (bb[3] - bb[1]) / SCALE
    draw.text((_s(958 + (194 - bw) / 2), _s(35 + (32 - bh) / 2 - 1)), badge_txt, font=FONT_MONO_SM, fill="#6ee7b7")

    # Hero title & subtitle
    draw.text((_s(48), _s(98)), "Antigravity-Cheaper", font=FONT_SANS_XL, fill="#f0f6fc")
    draw.text(
        (_s(48), _s(158)),
        "Progressive disclosure toolkit & cached stdio MCP symbol server for Google Antigravity.",
        font=FONT_SANS_REG,
        fill="#8b949e",
    )

    # Feature pills (data-driven)
    pills = [
        ("0 Runtime Deps", 48, 218, "#0b2942", "#388bfd", "#79c0ff"),
        ("Polyglot AST (4 Langs)", 282, 274, "#0b2942", "#388bfd", "#79c0ff"),
        (f"Cached MCP ({lat['mcp_cache_speedup_x']}x)", 572, 242, "#063b2a", "#2ea043", "#6ee7b7"),
        ("uv Native + agyc CLI", 830, 322, "#271c45", "#8957e5", "#d2a8ff"),
    ]
    for text, x, width, fill, outline, text_color in pills:
        draw.rounded_rectangle(_box(x, 220, x + width, 276), radius=_s(10), fill=fill, outline=outline, width=_s(1.8))
        bbox = draw.textbbox((0, 0), text, font=FONT_MONO_MD)
        tw = (bbox[2] - bbox[0]) / SCALE
        th = (bbox[3] - bbox[1]) / SCALE
        draw.text((_s(x + (width - tw) / 2), _s(220 + (56 - th) / 2 - 2)), text, font=FONT_MONO_MD, fill=text_color)

    _save_crisp(img, w, h, ASSETS / "banner.png")


def render_dark_architecture(data: dict[str, Any]) -> None:
    w, h = 1320, 760
    img = Image.new("RGB", (_s(w), _s(h)), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    w_data = data["workloads"]
    s_data = data["session_20_turns"]
    lat = data["runtime_latency_ms"]
    schema_tok = data["methodology"]["mcp_schema_tax_tokens_per_turn"]

    _draw_subtle_grid(draw, w, h, step=44)
    draw.rounded_rectangle(_box(12, 12, w - 12, h - 12), radius=_s(18), outline="#30363d", width=_s(2.5))
    draw.text((_s(44), _s(30)), "SYSTEM ARCHITECTURE & PROGRESSIVE DISCLOSURE PIPELINE", font=FONT_SANS_LG, fill="#f0f6fc")
    draw.text(
        (_s(44), _s(66)),
        f"Antigravity-Cheaper v{__version__} — 100% stdlib, mtime-cached stdio MCP, and prefix-locked Gemini context caching.",
        font=FONT_SANS_SM,
        fill="#8b949e",
    )

    # Col 1: Workspace Input
    draw.rounded_rectangle(_box(42, 114, 344, 720), radius=_s(14), fill="#161b22", outline="#30363d", width=_s(2))
    draw.text((_s(64), _s(136)), "WORKSPACE INPUT", font=FONT_MONO_LG, fill="#f0f6fc")
    draw.text((_s(64), _s(168)), "Raw source files, logs & rules", font=FONT_SANS_SM, fill="#8b949e")
    draw.line([_s(64), _s(196), _s(322), _s(196)], fill="#30363d", width=_s(1.5))

    w3_full_k = w_data["w3_massive_ci_log_triage"]["baseline_full_log_raw_tokens"] // 1000
    w4_k = w_data["w4_self_audit_src"]["baseline_raw_tokens"] // 1000
    inputs = [
        ("Polyglot Codebase", "Python, TS, Go, Rust modules", f"Unbounded: ~{w4_k}k raw tok", "#f85149", 216),
        ("CI / Test Crash Logs", "ANSI escapes + stack traces", f"15k lines: ~{w3_full_k}k raw tok", "#f85149", 352),
        ("Workspace Invariants", "AGENTS.md & .agents/rules", "Prefix >= 2,048 tokens", "#58a6ff", 488),
    ]
    for title, sub, stat, col, y in inputs:
        draw.rounded_rectangle(_box(62, y, 324, y + 114), radius=_s(10), fill="#21262d", outline="#30363d", width=_s(1.5))
        draw.text((_s(80), _s(y + 14)), title, font=FONT_SANS_MD, fill="#f0f6fc")
        draw.text((_s(80), _s(y + 46)), sub, font=FONT_SANS_SM, fill="#8b949e")
        draw.text((_s(80), _s(y + 76)), stat, font=FONT_MONO_SM, fill=col)

    draw.text((_s(64), _s(662)), "Without guard: O(N^2) runaway", font=FONT_MONO_SM, fill="#f85149")

    # Col 2: Progressive Disclosure Filters
    w2_delta = w_data["w2_polyglot_ast_interfaces"]["raw_token_delta_pct"]
    w4_delta = w_data["w4_self_audit_src"]["raw_token_delta_pct"]
    w3_cap_d = w_data["w3_massive_ci_log_triage"]["delta_vs_capped_2500_pct"]
    w3_full_d = w_data["w3_massive_ci_log_triage"]["delta_vs_full_log_pct"]
    filters = [
        ("1. Polyglot AST (agy_ast)", "Elides bodies (Py/TS/Go/Rust, 0 leaks)", f"{w2_delta:+.1f}% to {w4_delta:+.1f}% raw tokens", 122),
        ("2. PageRank Map (agy_repomap)", "Symbol graph centrality + .gitignore", "Strict 1,200-token budget", 268),
        ("3. Slicer & Hook (pack/sanitizer)", "SHA-256 slices + exit-code-safe hook", f"{w3_cap_d:+.1f}% to {w3_full_d:+.1f}% log tokens", 414),
        ("4. Prefix Lock (agy_prefix_lock)", "NFC + LF Merkle hash verification", f"{s_data['antigravity_cheaper']['effective_cache_hit_pct']:.1f}% warm cache hit", 560),
    ]
    for title, desc, metric, y in filters:
        draw.rounded_rectangle(_box(392, y, 836, y + 124), radius=_s(12), fill="#161b22", outline="#1f6feb", width=_s(2))
        draw.text((_s(414), _s(y + 18)), title, font=FONT_MONO_MD, fill="#58a6ff")
        draw.text((_s(414), _s(y + 54)), desc, font=FONT_SANS_SM, fill="#c9d1d9")
        draw.text((_s(414), _s(y + 86)), metric, font=FONT_MONO_SM, fill="#79c0ff")

    _draw_arrow(draw, 344, 273, 390, 184)
    _draw_arrow(draw, 344, 273, 390, 330)
    _draw_arrow(draw, 344, 409, 390, 476)
    _draw_arrow(draw, 344, 545, 390, 622)

    # Col 3: Stdio MCP Server
    draw.rounded_rectangle(_box(882, 168, 1116, 542), radius=_s(14), fill="#04261b", outline="#238636", width=_s(2.5))
    draw.text((_s(902), _s(192)), "Stdio MCP Server", font=FONT_MONO_LG, fill="#3fb950")
    draw.text((_s(902), _s(224)), "agy-mcp-server (stdlib)", font=FONT_MONO_SM, fill="#2ea043")
    draw.line([_s(902), _s(250), _s(1096), _s(250)], fill="#238636", width=_s(1.5))
    for idx, tname in enumerate(["get_repo_map", "get_file_skeleton", "get_bounded_slice", "get_symbol_subgraph"]):
        draw.text((_s(902), _s(272 + idx * 38)), f"- {tname}", font=FONT_MONO_SM, fill="#7ee787")

    draw.rounded_rectangle(_box(902, 434, 1096, 478), radius=_s(8), fill="#1b472e", outline="#238636", width=_s(1.5))
    draw.text((_s(914), _s(448)), f"warm: {lat['mcp_get_repo_map_warm_cached_ms']:.1f}ms ({lat['mcp_cache_speedup_x']}x)", font=FONT_MONO_SM, fill="#6ee7b7")
    draw.text((_s(908), _s(498)), f"Schema tax: {schema_tok} tok", font=FONT_MONO_XS, fill="#8b949e")

    for y_src in (184, 330, 476, 622):
        _draw_arrow(draw, 836, y_src, 880, 355)

    # Col 4: LLM Agent Output Card
    draw.rounded_rectangle(_box(1152, 168, 1292, 542), radius=_s(14), fill="#2b1d03", outline="#9e6a03", width=_s(2.5))
    draw.text((_s(1168), _s(192)), "AGY AGENT", font=FONT_MONO_MD, fill="#e3b341")
    draw.text((_s(1168), _s(220)), "Gemini 2.5-4", font=FONT_MONO_XS, fill="#d29922")
    draw.line([_s(1168), _s(244), _s(1276), _s(244)], fill="#9e6a03", width=_s(1.5))

    tot_delta = s_data["deltas"]["total_tokens_pct"]
    cost_delta = s_data["deltas"]["cost_vs_baseline_70pct_cache_pro_pct"]

    draw.rounded_rectangle(_box(1164, 268, 1280, 352), radius=_s(8), fill="#3d2b02", outline="#d29922", width=_s(1.5))
    draw.text((_s(1176), _s(284)), f"{tot_delta:+.1f}%", font=FONT_MONO_LG, fill="#f2cc60")
    draw.text((_s(1176), _s(318)), "Raw Tokens", font=FONT_MONO_XS, fill="#e3b341")

    draw.rounded_rectangle(_box(1164, 374, 1280, 458), radius=_s(8), fill="#04261b", outline="#238636", width=_s(1.5))
    draw.text((_s(1176), _s(390)), f"{cost_delta:+.1f}%", font=FONT_MONO_LG, fill="#3fb950")
    draw.text((_s(1176), _s(424)), "20t Cost*", font=FONT_MONO_XS, fill="#7ee787")

    draw.text((_s(1168), _s(484)), "0 runtime", font=FONT_MONO_XS, fill="#8b949e")
    draw.text((_s(1168), _s(502)), "deps (uv)", font=FONT_MONO_XS, fill="#8b949e")

    _draw_arrow(draw, 1116, 355, 1150, 355, color="#3fb950", width=3.0)

    _save_crisp(img, w, h, ASSETS / "architecture.png")


def render_benchmark_comparison(data: dict[str, Any]) -> None:
    w, h = 1360, 760
    img = Image.new("RGB", (_s(w), _s(h)), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    w_data = data["workloads"]
    s_data = data["session_20_turns"]
    costs = s_data["costs_usd"]
    deltas = s_data["deltas"]
    lat = data["runtime_latency_ms"]
    tbt = s_data["turn_by_turn"]
    schema_tok = data["methodology"]["mcp_schema_tax_tokens_per_turn"]

    _draw_subtle_grid(draw, w, h, step=40)
    draw.rounded_rectangle(_box(12, 12, w - 12, h - 12), radius=_s(16), outline="#30363d", width=_s(2.5))

    # Header + Legend (zero overlap)
    draw.text((_s(42), _s(28)), f"BASELINE vs. ANTIGRAVITY-CHEAPER v{__version__}", font=FONT_SANS_LG, fill="#f0f6fc")
    draw.text(
        (_s(42), _s(64)),
        f"Data-driven benchmark: raw tokens (+{schema_tok} tok/turn MCP schema tax), O(N^2) 20-turn curve & USD cost.",
        font=FONT_SANS_SM,
        fill="#8b949e",
    )

    draw.rounded_rectangle(_box(982, 34, 1002, 52), radius=_s(4), fill="#f85149")
    draw.text((_s(1010), _s(34)), "Baseline", font=FONT_MONO_SM, fill="#c9d1d9")
    draw.rounded_rectangle(_box(1110, 34, 1130, 52), radius=_s(4), fill="#2ea043")
    draw.text((_s(1138), _s(34)), "Antigravity-Cheaper", font=FONT_MONO_SM, fill="#c9d1d9")

    # =====================================================================
    # LEFT PANEL: Workload Raw Token Bars (W1..W4 + W5 Total)
    # =====================================================================
    draw.rounded_rectangle(_box(38, 102, 686, 720), radius=_s(12), fill="#161b22", outline="#30363d", width=_s(1.8))
    draw.text((_s(60), _s(122)), "RAW TOKEN VOLUME BY WORKLOAD (LOWER IS BETTER)", font=FONT_MONO_MD, fill="#58a6ff")

    rows = [
        (
            "W1: Polyglot Explore (48 files, 4 langs)",
            w_data["w1_polyglot_exploration"]["baseline_raw_tokens"],
            w_data["w1_polyglot_exploration"]["cheaper_with_schema_tax_tokens"],
            w_data["w1_polyglot_exploration"]["raw_token_delta_pct"],
        ),
        (
            "W2: Polyglot AST (TS/Go multiline + Rust 'a)",
            w_data["w2_polyglot_ast_interfaces"]["baseline_raw_tokens"],
            w_data["w2_polyglot_ast_interfaces"]["cheaper_raw_tokens"],
            w_data["w2_polyglot_ast_interfaces"]["raw_token_delta_pct"],
        ),
        (
            "W3: 15k ANSI CI Log (vs 2.5k capped tail)",
            w_data["w3_massive_ci_log_triage"]["baseline_capped_2500_lines_raw_tokens"],
            w_data["w3_massive_ci_log_triage"]["cheaper_packed_plus_expand_raw_tokens"],
            w_data["w3_massive_ci_log_triage"]["delta_vs_capped_2500_pct"],
        ),
        (
            f"W4: {w_data['w4_self_audit_src']['description'].replace('Production package ', '')}",
            w_data["w4_self_audit_src"]["baseline_raw_tokens"],
            w_data["w4_self_audit_src"]["cheaper_with_schema_tax_tokens"],
            w_data["w4_self_audit_src"]["raw_token_delta_pct"],
        ),
        (
            "W5: 20-Turn Cumulative Raw Input",
            s_data["baseline"]["total_raw_input_tokens"],
            s_data["antigravity_cheaper"]["total_raw_input_tokens"],
            s_data["deltas"]["raw_input_tokens_pct"],
        ),
    ]

    bar_x = 60
    bar_max_w = 452
    y_start = 166
    row_step = 108
    for idx, (label, base_v, chp_v, delta_pct) in enumerate(rows):
        y = y_start + idx * row_step
        draw.text((_s(bar_x), _s(y)), label, font=FONT_SANS_SM, fill="#f0f6fc")
        # Delta pill right-aligned
        draw.rounded_rectangle(_box(568, y - 3, 664, y + 23), radius=_s(6), fill="#063b2a", outline="#238636", width=_s(1))
        draw.text((_s(580), _s(y + 1)), f"{delta_pct:+.1f}%", font=FONT_MONO_SM, fill="#3fb950")

        # Baseline bar
        draw.rounded_rectangle(_box(bar_x, y + 30, bar_x + bar_max_w, y + 52), radius=_s(5), fill="#b62324")
        draw.text((_s(bar_x + bar_max_w + 12), _s(y + 33)), f"{base_v:,}", font=FONT_MONO_XS, fill="#ffa198")

        # Cheaper proportional bar
        ratio = max(0.018, min(1.0, chp_v / max(1, base_v)))
        chp_w = max(10, int(bar_max_w * ratio))
        draw.rounded_rectangle(_box(bar_x, y + 60, bar_x + chp_w, y + 82), radius=_s(5), fill="#2ea043")
        draw.text((_s(bar_x + chp_w + 12), _s(y + 63)), f"{chp_v:,}", font=FONT_MONO_XS, fill="#7ee787")

    # =====================================================================
    # RIGHT TOP PANEL: Real 20-Turn O(N^2) Cumulative Token Growth Curve
    # =====================================================================
    draw.rounded_rectangle(_box(710, 102, 1322, 434), radius=_s(12), fill="#161b22", outline="#30363d", width=_s(1.8))
    draw.text((_s(732), _s(122)), "20-TURN CUMULATIVE INPUT GROWTH — O(N^2) vs BOUNDED", font=FONT_MONO_MD, fill="#f0f6fc")

    px1, py1, px2, py2 = 778, 162, 1296, 386
    pw = px2 - px1
    ph = py2 - py1
    max_y = max(item["baseline_cumulative_input"] for item in tbt)
    y_ceil = math.ceil(max_y / 500_000) * 500_000  # 3.5M

    # Horizontal gridlines + Y labels
    for k in range(5):
        frac = k / 4.0
        gy = py2 - frac * ph
        draw.line([_s(px1), _s(gy), _s(px2), _s(gy)], fill="#21262d", width=_s(1))
        val_m = (y_ceil * frac) / 1_000_000.0
        lbl = "0" if k == 0 else f"{val_m:.1f}M"
        draw.text((_s(726), _s(gy - 7)), lbl, font=FONT_MONO_XS, fill="#8b949e")

    # X axis ticks (turns 1, 5, 10, 15, 20)
    for t_mark in (1, 5, 10, 15, 20):
        gx = px1 + ((t_mark - 1) / 19.0) * pw
        draw.line([_s(gx), _s(py2), _s(gx), _s(py2 + 5)], fill="#6e7681", width=_s(1))
        draw.text((_s(gx - 10), _s(py2 + 10)), f"T{t_mark}", font=FONT_MONO_XS, fill="#8b949e")

    # Axes border
    draw.line([_s(px1), _s(py1), _s(px1), _s(py2)], fill="#30363d", width=_s(1.5))
    draw.line([_s(px1), _s(py2), _s(px2), _s(py2)], fill="#30363d", width=_s(1.5))

    def _pts(key: str) -> list[tuple[int, int]]:
        pts = []
        for item in tbt:
            tx = px1 + ((item["turn"] - 1) / 19.0) * pw
            ty = py2 - (item[key] / y_ceil) * ph
            pts.append((_s(tx), _s(ty)))
        return pts

    base_pts = _pts("baseline_cumulative_input")
    chp_pts = _pts("cheaper_cumulative_input")

    # Subtle shaded fill under Baseline curve (overlay)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    odraw.polygon(base_pts + [(_s(px2), _s(py2)), (_s(px1), _s(py2))], fill=(248, 81, 73, 35))
    odraw.polygon(chp_pts + [(_s(px2), _s(py2)), (_s(px1), _s(py2))], fill=(46, 160, 67, 55))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    draw.line(base_pts, fill="#f85149", width=_s(3.2), joint="curve")
    draw.line(chp_pts, fill="#3fb950", width=_s(3.2), joint="curve")

    # Highlight endpoints
    bx_end, by_end = base_pts[-1]
    cx_end, cy_end = chp_pts[-1]
    draw.ellipse([bx_end - _s(4.5), by_end - _s(4.5), bx_end + _s(4.5), by_end + _s(4.5)], fill="#f85149")
    draw.ellipse([cx_end - _s(4.5), cy_end - _s(4.5), cx_end + _s(4.5), cy_end + _s(4.5)], fill="#3fb950")

    # Endpoint callout labels
    draw.text((_s(px2 - 140), _s(py1 + 4)), f"{s_data['baseline']['total_raw_input_tokens']:,} tok", font=FONT_MONO_SM, fill="#ffa198")
    draw.text((_s(px2 - 170), _s(py2 - 32)), f"{s_data['antigravity_cheaper']['total_raw_input_tokens']:,} tok (flat)", font=FONT_MONO_SM, fill="#7ee787")

    # =====================================================================
    # RIGHT BOTTOM PANEL: 20-Turn USD Cost + Latency Cards
    # =====================================================================
    # Bottom-left card: USD Costs (Pro & Flash)
    draw.rounded_rectangle(_box(710, 452, 1028, 720), radius=_s(12), fill="#161b22", outline="#30363d", width=_s(1.8))
    draw.text((_s(730), _s(472)), "20-TURN COST (USD)", font=FONT_MONO_MD, fill="#3fb950")

    draw.text((_s(730), _s(508)), "Gemini Pro", font=FONT_SANS_MD, fill="#f0f6fc")
    draw.text((_s(730), _s(536)), f"Base (0% cache):  ${costs['baseline_no_cache']['pro_usd']:.4f}", font=FONT_MONO_XS, fill="#ffa198")
    draw.text((_s(730), _s(556)), f"Base (70% cache): ${costs['baseline_implicit_70pct_cache']['pro_usd']:.4f}", font=FONT_MONO_XS, fill="#e3b341")
    draw.text((_s(730), _s(576)), f"Cheaper v{__version__}:   ${costs['antigravity_cheaper_v1_1']['pro_usd']:.4f} ({deltas['cost_vs_baseline_70pct_cache_pro_pct']:+.1f}%)", font=FONT_MONO_XS, fill="#3fb950")

    draw.line([_s(730), _s(604), _s(1008), _s(604)], fill="#30363d", width=_s(1))

    draw.text((_s(730), _s(616)), "Gemini Flash", font=FONT_SANS_MD, fill="#f0f6fc")
    draw.text((_s(730), _s(644)), f"Base (0% cache):  ${costs['baseline_no_cache']['flash_usd']:.4f}", font=FONT_MONO_XS, fill="#ffa198")
    draw.text((_s(730), _s(664)), f"Base (70% cache): ${costs['baseline_implicit_70pct_cache']['flash_usd']:.4f}", font=FONT_MONO_XS, fill="#e3b341")
    draw.text((_s(730), _s(684)), f"Cheaper v{__version__}:   ${costs['antigravity_cheaper_v1_1']['flash_usd']:.4f} ({deltas['cost_vs_baseline_70pct_cache_flash_pct']:+.1f}%)", font=FONT_MONO_XS, fill="#3fb950")

    # Bottom-right card: Runtime Latency & Overhead
    draw.rounded_rectangle(_box(1046, 452, 1322, 720), radius=_s(12), fill="#04261b", outline="#238636", width=_s(1.8))
    draw.text((_s(1066), _s(472)), "RUNTIME SPEED", font=FONT_MONO_MD, fill="#7ee787")

    metrics_rt = [
        ("MCP Cold (48 files)", f"{lat['mcp_get_repo_map_cold_48_files_ms']:.1f} ms", "#c9d1d9"),
        ("MCP Warm (mtime hit)", f"{lat['mcp_get_repo_map_warm_cached_ms']:.1f} ms ({lat['mcp_cache_speedup_x']}x)", "#3fb950"),
        ("AST 4-Lang Skeleton", f"{lat['ast_4_polyglot_files_ms']:.1f} ms (0 leaks)", "#7ee787"),
        ("15k-Line Pack+Expand", f"{lat['pack_and_expand_15k_line_log_ms']:.1f} ms", "#c9d1d9"),
        ("MCP Schema Tax", f"{schema_tok} tok / turn", "#e3b341"),
    ]
    for i, (m_lbl, m_val, m_col) in enumerate(metrics_rt):
        my = 510 + i * 40
        draw.text((_s(1066), _s(my)), m_lbl, font=FONT_SANS_XS, fill="#8b949e")
        draw.text((_s(1066), _s(my + 16)), m_val, font=FONT_MONO_SM, fill=m_col)

    _save_crisp(img, w, h, ASSETS / "benchmark_comparison.png")


if __name__ == "__main__":
    bench_data = _load_bench()
    render_dark_banner(bench_data)
    render_dark_architecture(bench_data)
    render_benchmark_comparison(bench_data)
