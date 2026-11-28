"""High-legibility Dark Mode asset generator for Antigravity-Cheaper.

Cross-platform font discovery (Windows, macOS, Linux + Pillow fallback) with zero hardcoded host paths.
Generates:
  - assets/banner.png
  - assets/architecture.png
  - assets/benchmark_comparison.png (rendered directly from benchmarks/data/v1_1_benchmark_results.json)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from antigravity_cheaper import __version__  # noqa: E402

ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)


def _find_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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
                    return ImageFont.truetype(str(fp), size)
                except Exception:
                    continue
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


MONO_BOLD = ["consolab.ttf", "DejaVuSansMono-Bold.ttf", "Menlo.ttc", "LiberationMono-Bold.ttf"]
MONO_REG = ["consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc", "LiberationMono-Regular.ttf"]
SANS_BOLD = ["segoeuib.ttf", "DejaVuSans-Bold.ttf", "SFNS.ttf", "LiberationSans-Bold.ttf"]
SANS_REG = ["segoeui.ttf", "DejaVuSans.ttf", "SFNS.ttf", "LiberationSans-Regular.ttf"]

FONT_MONO_LG = _find_font(MONO_BOLD, 24)
FONT_MONO_MD = _find_font(MONO_BOLD, 19)
FONT_MONO_SM = _find_font(MONO_REG, 16)
FONT_MONO_XS = _find_font(MONO_REG, 14)

FONT_SANS_XL = _find_font(SANS_BOLD, 46)
FONT_SANS_LG = _find_font(SANS_BOLD, 28)
FONT_SANS_MD = _find_font(SANS_BOLD, 21)
FONT_SANS_REG = _find_font(SANS_REG, 19)
FONT_SANS_SM = _find_font(SANS_REG, 15)


def render_dark_banner() -> None:
    w, h = 1200, 320
    img = Image.new("RGB", (w, h), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, w - 12, h - 12], radius=16, fill="#0d1117", outline="#30363d", width=3)

    # Top bar
    draw.rounded_rectangle([28, 26, w - 28, 80], radius=10, fill="#161b22", outline="#30363d", width=2)
    draw.ellipse([50, 42, 72, 64], fill="#f85149")
    draw.ellipse([82, 42, 104, 64], fill="#d29922")
    draw.ellipse([114, 42, 136, 64], fill="#2ea043")
    draw.text(
        (156, 41),
        f"antigravity-cheaper  /  v{__version__}  /  zero-dependency stdlib + uv",
        font=FONT_MONO_MD,
        fill="#8b949e",
    )

    draw.text((50, 102), "Antigravity-Cheaper", font=FONT_SANS_XL, fill="#f0f6fc")
    draw.text(
        (50, 164),
        "Progressive disclosure toolkit & cached stdio MCP symbol server for Google Antigravity.",
        font=FONT_SANS_REG,
        fill="#8b949e",
    )

    pills = [
        ("Zero Runtime Deps", 50, 240, "#0b2942", "#58a6ff", "#79c0ff"),
        ("Polyglot AST (4 Langs)", 306, 278, "#0b2942", "#58a6ff", "#79c0ff"),
        ("Cached MCP (11.9x)", 600, 250, "#063b2a", "#34d399", "#6ee7b7"),
        ("uv Native + agyc CLI", 866, 284, "#271c45", "#a78bfa", "#c4b5fd"),
    ]
    for text, x, width, fill, outline, text_color in pills:
        draw.rounded_rectangle([x, 222, x + width, 278], radius=10, fill=fill, outline=outline, width=2)
        draw.text((x + 18, 238), text, font=FONT_MONO_MD, fill=text_color)

    img.save(ASSETS / "banner.png", optimize=True)
    print("Rendered assets/banner.png")


def render_dark_architecture() -> None:
    w, h = 1320, 760
    img = Image.new("RGB", (w, h), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, w - 12, h - 12], radius=18, fill="#0d1117", outline="#30363d", width=3)
    draw.text((45, 34), "SYSTEM ARCHITECTURE & PROGRESSIVE DISCLOSURE PIPELINE", font=FONT_SANS_LG, fill="#f0f6fc")
    draw.text(
        (45, 72),
        f"Antigravity-Cheaper v{__version__} — zero runtime dependencies, mtime-cached MCP, and prefix-locked Gemini caching.",
        font=FONT_SANS_REG,
        fill="#8b949e",
    )

    # Col 1: Workspace Input
    draw.rounded_rectangle([45, 122, 345, 720], radius=14, fill="#161b22", outline="#30363d", width=3)
    draw.text((68, 146), "WORKSPACE INPUT", font=FONT_MONO_LG, fill="#f0f6fc")
    draw.text((68, 180), "Raw files, traces & rules", font=FONT_SANS_SM, fill="#8b949e")
    draw.line([68, 208, 322, 208], fill="#30363d", width=2)

    inputs = [
        ("Polyglot Codebase", "Python, TS, Go, Rust modules", "Unbounded: 10k-60k+ tok", "#f85149", 228),
        ("CI / Test Crash Logs", "ANSI noise + stack traces", "15k lines: ~382k raw tok", "#f85149", 360),
        ("Workspace Invariants", "AGENTS.md / .agents/rules", "Prefix >= 2,048 tokens", "#58a6ff", 492),
    ]
    for title, sub, stat, col, y in inputs:
        draw.rounded_rectangle([65, y, 325, y + 112], radius=10, fill="#21262d", outline="#30363d", width=2)
        draw.text((84, y + 12), title, font=FONT_SANS_MD, fill="#f0f6fc")
        draw.text((84, y + 44), sub, font=FONT_SANS_SM, fill="#8b949e")
        draw.text((84, y + 74), stat, font=FONT_MONO_SM, fill=col)

    draw.text((68, 660), "Without guard: O(N^2) growth", font=FONT_MONO_SM, fill="#f85149")

    # Col 2: Context Guard Filters
    filters = [
        ("1. AST Skeletonizer (agy_ast)", "Elides bodies across Py/TS/Go/Rust", "-62.7% to -80.2% raw chars", 128),
        ("2. PageRank RepoMap (agy_repomap)", "Symbol graph centrality + .gitignore", "Strict 1,200 token budget", 268),
        ("3. Slicer & Hook (agy_pack/sanitizer)", "SHA-256 slices + exit-code-safe hook", "-97.9% to -99.6% log tokens", 408),
        ("4. Prefix Lock (agy_prefix_lock)", "NFC + LF Merkle hash verification", "Warm Gemini cache reuse", 548),
    ]
    for title, desc, metric, y in filters:
        draw.rounded_rectangle([385, y, 835, y + 120], radius=12, fill="#161b22", outline="#1f6feb", width=3)
        draw.text((408, y + 16), title, font=FONT_MONO_MD, fill="#58a6ff")
        draw.text((408, y + 52), desc, font=FONT_SANS_SM, fill="#c9d1d9")
        draw.text((408, y + 84), metric, font=FONT_MONO_SM, fill="#79c0ff")

    draw.line([345, 284, 385, 188], fill="#8b949e", width=3)
    draw.line([345, 284, 385, 328], fill="#8b949e", width=3)
    draw.line([345, 416, 385, 468], fill="#8b949e", width=3)
    draw.line([345, 548, 385, 608], fill="#8b949e", width=3)

    # Col 3: Stdio MCP Server
    draw.rounded_rectangle([875, 165, 1115, 515], radius=14, fill="#04261b", outline="#238636", width=3)
    draw.text((896, 190), "Stdio MCP Server", font=FONT_MONO_LG, fill="#3fb950")
    draw.text((896, 224), "agy-mcp-server (stdlib)", font=FONT_MONO_SM, fill="#2ea043")
    draw.line([896, 250, 1094, 250], fill="#238636", width=2)
    for idx, tname in enumerate(["get_repo_map", "get_file_skeleton", "get_bounded_slice", "get_symbol_subgraph"]):
        draw.text((896, 272 + idx * 38), f"- {tname}", font=FONT_MONO_SM, fill="#7ee787")
    draw.rounded_rectangle([896, 444, 1094, 492], radius=8, fill="#1b472e", outline="#238636", width=2)
    draw.text((910, 458), "mtime cache: 6.5ms", font=FONT_MONO_SM, fill="#3fb950")

    for y_src in (188, 328, 468, 608):
        draw.line([835, y_src, 875, 340], fill="#8b949e", width=3)

    # Col 4: LLM Agent
    draw.rounded_rectangle([1145, 165, 1290, 515], radius=14, fill="#2b1d03", outline="#9e6a03", width=3)
    draw.text((1160, 192), "AGY AGENT", font=FONT_MONO_MD, fill="#e3b341")
    draw.text((1160, 222), "Gemini 2.5-4", font=FONT_MONO_XS, fill="#d29922")
    draw.line([1160, 246, 1275, 246], fill="#9e6a03", width=2)

    draw.rounded_rectangle([1156, 270, 1278, 348], radius=8, fill="#3d2b02", outline="#d29922", width=2)
    draw.text((1168, 282), "-95.9%", font=FONT_MONO_LG, fill="#f2cc60")
    draw.text((1168, 314), "Raw Tokens", font=FONT_MONO_XS, fill="#e3b341")

    draw.rounded_rectangle([1156, 368, 1278, 446], radius=8, fill="#04261b", outline="#238636", width=2)
    draw.text((1168, 380), "-94.6%", font=FONT_MONO_LG, fill="#3fb950")
    draw.text((1168, 412), "20t Cost*", font=FONT_MONO_XS, fill="#7ee787")

    draw.text((1158, 466), "Schema: 573t", font=FONT_MONO_XS, fill="#8b949e")
    draw.line([1115, 340, 1145, 340], fill="#238636", width=4)

    img.save(ASSETS / "architecture.png", optimize=True)
    print("Rendered assets/architecture.png")


def render_benchmark_comparison() -> None:
    bench_json = ROOT / "benchmarks" / "data" / "v1_1_benchmark_results.json"
    if not bench_json.is_file():
        print("Skipping benchmark_comparison.png (run benchmarks/run_efficiency_benchmark.py first)")
        return

    data = json.loads(bench_json.read_text(encoding="utf-8"))
    w_data = data["workloads"]
    s_data = data["session_20_turns"]
    lat = data["runtime_latency_ms"]

    w, h = 1280, 680
    img = Image.new("RGB", (w, h), (13, 17, 23))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([12, 12, w - 12, h - 12], radius=16, fill="#0d1117", outline="#30363d", width=3)
    draw.text((44, 30), f"BASELINE vs. ANTIGRAVITY-CHEAPER v{__version__}", font=FONT_SANS_LG, fill="#f0f6fc")
    draw.text(
        (44, 68),
        "Empirical raw tokens (incl. +573 tok/turn MCP schema tax), 20-turn cost & warm-cache latency.",
        font=FONT_SANS_SM,
        fill="#8b949e",
    )

    # Legend (top-right, cleanly separated from title)
    draw.rounded_rectangle([910, 36, 932, 56], radius=4, fill="#f85149")
    draw.text((940, 36), "Baseline", font=FONT_MONO_SM, fill="#c9d1d9")
    draw.rounded_rectangle([1046, 36, 1068, 56], radius=4, fill="#2ea043")
    draw.text((1076, 36), "Antigravity-Cheaper", font=FONT_MONO_SM, fill="#c9d1d9")

    # Left panel: Workload Raw Token Bars
    draw.rounded_rectangle([40, 110, 770, 636], radius=12, fill="#161b22", outline="#30363d", width=2)
    draw.text((62, 130), "RAW TOKEN VOLUME BY WORKLOAD (LOWER IS BETTER)", font=FONT_MONO_MD, fill="#58a6ff")

    rows = [
        (
            "W1: Polyglot Explore (48 files)",
            w_data["w1_polyglot_exploration"]["baseline_raw_tokens"],
            w_data["w1_polyglot_exploration"]["cheaper_with_schema_tax_tokens"],
            w_data["w1_polyglot_exploration"]["raw_token_delta_pct"],
        ),
        (
            "W2: Polyglot AST (Py/TS/Go/Rs)",
            w_data["w2_polyglot_ast_interfaces"]["baseline_raw_tokens"],
            w_data["w2_polyglot_ast_interfaces"]["cheaper_raw_tokens"],
            w_data["w2_polyglot_ast_interfaces"]["raw_token_delta_pct"],
        ),
        (
            "W3: 15k CI Log (vs 2.5k tail)",
            w_data["w3_massive_ci_log_triage"]["baseline_capped_2500_lines_raw_tokens"],
            w_data["w3_massive_ci_log_triage"]["cheaper_packed_plus_expand_raw_tokens"],
            w_data["w3_massive_ci_log_triage"]["delta_vs_capped_2500_pct"],
        ),
        (
            "W4: Production Repo src/ (16 py)",
            w_data["w4_self_audit_src"]["baseline_raw_tokens"],
            w_data["w4_self_audit_src"]["cheaper_with_schema_tax_tokens"],
            w_data["w4_self_audit_src"]["raw_token_delta_pct"],
        ),
        (
            "W5: 20-Turn Cumulative Input",
            s_data["baseline"]["total_raw_input_tokens"],
            s_data["antigravity_cheaper"]["total_raw_input_tokens"],
            s_data["deltas"]["raw_input_tokens_pct"],
        ),
    ]

    bar_x = 64
    bar_max_w = 520
    y_start = 176
    row_step = 90
    for idx, (label, base_v, chp_v, delta_pct) in enumerate(rows):
        y = y_start + idx * row_step
        draw.text((bar_x, y), label, font=FONT_SANS_SM, fill="#f0f6fc")
        draw.text((bar_x + 540, y), f"{delta_pct:+.1f}%", font=FONT_MONO_MD, fill="#3fb950")

        # Baseline full-width bar (100% reference per row)
        draw.rounded_rectangle([bar_x, y + 26, bar_x + bar_max_w, y + 46], radius=4, fill="#b62324")
        draw.text((bar_x + bar_max_w + 12, y + 26), f"{base_v:,}", font=FONT_MONO_XS, fill="#ffa198")

        # Cheaper proportional bar
        ratio = max(0.015, min(1.0, chp_v / max(1, base_v)))
        chp_w = max(8, int(bar_max_w * ratio))
        draw.rounded_rectangle([bar_x, y + 52, bar_x + chp_w, y + 72], radius=4, fill="#2ea043")
        draw.text((bar_x + chp_w + 12, y + 52), f"{chp_v:,}", font=FONT_MONO_XS, fill="#7ee787")

    # Right panel: 20-Turn Cost Cards & Latency
    draw.rounded_rectangle([796, 110, 1240, 636], radius=12, fill="#161b22", outline="#30363d", width=2)
    draw.text((818, 130), "20-TURN COST & SPEED SUMMARY", font=FONT_MONO_MD, fill="#3fb950")

    costs = s_data["costs_usd"]
    deltas = s_data["deltas"]

    # Card 1: Gemini Pro Cost
    draw.rounded_rectangle([818, 174, 1218, 304], radius=10, fill="#21262d", outline="#30363d", width=2)
    draw.text((836, 188), "Gemini Pro (20-Turn Session)", font=FONT_SANS_MD, fill="#f0f6fc")
    draw.text(
        (836, 220),
        f"Baseline (0% cache):   ${costs['baseline_no_cache']['pro_usd']:.4f}",
        font=FONT_MONO_SM,
        fill="#ffa198",
    )
    draw.text(
        (836, 244),
        f"Baseline (70% cache):  ${costs['baseline_implicit_70pct_cache']['pro_usd']:.4f}",
        font=FONT_MONO_SM,
        fill="#e3b341",
    )
    draw.text(
        (836, 268),
        f"Cheaper v{__version__}:        ${costs['antigravity_cheaper_v1_1']['pro_usd']:.4f} ({deltas['cost_vs_baseline_70pct_cache_pro_pct']:+.1f}%)",
        font=FONT_MONO_SM,
        fill="#3fb950",
    )

    # Card 2: Gemini Flash Cost
    draw.rounded_rectangle([818, 322, 1218, 452], radius=10, fill="#21262d", outline="#30363d", width=2)
    draw.text((836, 336), "Gemini Flash (20-Turn Session)", font=FONT_SANS_MD, fill="#f0f6fc")
    draw.text(
        (836, 368),
        f"Baseline (0% cache):   ${costs['baseline_no_cache']['flash_usd']:.4f}",
        font=FONT_MONO_SM,
        fill="#ffa198",
    )
    draw.text(
        (836, 392),
        f"Baseline (70% cache):  ${costs['baseline_implicit_70pct_cache']['flash_usd']:.4f}",
        font=FONT_MONO_SM,
        fill="#e3b341",
    )
    draw.text(
        (836, 416),
        f"Cheaper v{__version__}:        ${costs['antigravity_cheaper_v1_1']['flash_usd']:.4f} ({deltas['cost_vs_baseline_70pct_cache_flash_pct']:+.1f}%)",
        font=FONT_MONO_SM,
        fill="#3fb950",
    )

    # Card 3: Runtime Latency & Integrity
    draw.rounded_rectangle([818, 470, 1218, 616], radius=10, fill="#04261b", outline="#238636", width=2)
    draw.text((836, 484), "Runtime Efficiency (v1.1.0)", font=FONT_SANS_MD, fill="#7ee787")
    draw.text(
        (836, 518),
        f"MCP Cold (48 files):   {lat['mcp_get_repo_map_cold_48_files_ms']:.1f} ms",
        font=FONT_MONO_SM,
        fill="#c9d1d9",
    )
    draw.text(
        (836, 542),
        f"MCP Warm (mtime hit):  {lat['mcp_get_repo_map_warm_cached_ms']:.1f} ms ({lat['mcp_cache_speedup_x']}x)",
        font=FONT_MONO_SM,
        fill="#3fb950",
    )
    draw.text(
        (836, 566),
        f"Polyglot AST (4 lang): {lat['ast_4_polyglot_files_ms']:.1f} ms (0 leaks)",
        font=FONT_MONO_SM,
        fill="#7ee787",
    )
    draw.text(
        (836, 590),
        f"15k-Line Pack+Expand:  {lat['pack_and_expand_15k_line_log_ms']:.1f} ms",
        font=FONT_MONO_SM,
        fill="#c9d1d9",
    )

    img.save(ASSETS / "benchmark_comparison.png", optimize=True)
    print("Rendered assets/benchmark_comparison.png")


if __name__ == "__main__":
    render_dark_banner()
    render_dark_architecture()
    render_benchmark_comparison()
