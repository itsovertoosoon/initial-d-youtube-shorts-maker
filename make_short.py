#!/usr/bin/env python3
"""
IDSF YouTube Shorts Generator
Converts 1920x1080 OBS recordings into 1080x1920 YouTube Shorts.

Single clip:
  python make_short.py -i input.mkv [-t "Title"] [-l baka|what] [-s 1:00] [-e 2:00] [-o out.mp4]

Batch:
  python make_short.py --batch clips.csv
"""

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

# ── Layout crop coordinates (measured from 1920x1080 OBS source) ──────────────

LAYOUTS = {
    "baka": {"game_x": 160, "game_w": 890},
    "what": {"game_x": 196, "game_w": 854},
}
GAME_Y = 35
GAME_H = 1008

WCAM_X, WCAM_Y, WCAM_W, WCAM_H = 1442, 655, 452, 368

# ── Output canvas (1080x1920 Shorts) ─────────────────────────────────────────

OUT_W, OUT_H = 1080, 1920
TITLE_ZONE_H = 290
GAME_ZONE_Y = 290
GAME_ZONE_H = 1050
WCAM_ZONE_Y = 1374
WCAM_SCALED_W = 629   # 512 * (452/368), rounded
WCAM_SCALED_H = 512
WCAM_OFFSET_X = (OUT_W - WCAM_SCALED_W) // 2  # 225


# ── FFmpeg detection ──────────────────────────────────────────────────────────

def _find_ffmpeg() -> str:
    """Return path to ffmpeg executable, or exit with an error."""
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    candidates = [
        r"C:\Users\mvlou\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1-full_build\bin\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    ]
    for p in candidates:
        if Path(p).exists():
            return p
    sys.exit("ffmpeg not found — install it or add it to PATH.")


# ── Font detection ────────────────────────────────────────────────────────────

def _resolve_font() -> str | None:
    """Return a font path FFmpeg can use, or None to let FFmpeg pick its default."""
    import os
    if env := os.environ.get("FONT_PATH"):
        return env
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # WSL / Debian
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",  # Fedora
        "/Library/Fonts/Arial Bold.ttf",                           # macOS
        r"C:/Windows/Fonts/arialbd.ttf",                           # Windows native
    ]
    for p in candidates:
        if Path(p).exists():
            return p
    return None


# ── Filter graph ──────────────────────────────────────────────────────────────

def _build_filter(layout: str, title: str) -> str:
    lyt = LAYOUTS[layout]
    gx, gw = lyt["game_x"], lyt["game_w"]

    game = (
        f"[0:v]crop={gw}:{GAME_H}:{gx}:{GAME_Y},"
        f"scale={OUT_W}:{GAME_ZONE_H}[game]"
    )
    wcam = (
        f"[0:v]crop={WCAM_W}:{WCAM_H}:{WCAM_X}:{WCAM_Y},"
        f"scale={WCAM_SCALED_W}:{WCAM_SCALED_H}[wcam]"
    )
    base = f"color=black:s={OUT_W}x{OUT_H}:r=60[base]"
    comp1 = f"[base][game]overlay=0:{GAME_ZONE_Y}[v1]"
    comp2 = f"[v1][wcam]overlay={WCAM_OFFSET_X}:{WCAM_ZONE_Y}[v2]"

    if title:
        font = _resolve_font()
        if font:
            # Escape Windows drive-letter colon (C: → C\:) so FFmpeg doesn't
            # treat it as a key-value separator in the filter string.
            escaped_font = font.replace(":", "\\:")
            fontfile_clause = f"fontfile='{escaped_font}':"
        else:
            fontfile_clause = ""
        # Escape single quotes and backslashes in title for FFmpeg drawtext
        safe_title = title.replace("\\", "\\\\").replace("'", "\\'")
        drawtext = (
            f"[v2]drawtext="
            f"text='{safe_title}':"
            f"{fontfile_clause}"
            f"fontcolor=white:"
            f"fontsize=72:"
            f"x=(w-text_w)/2:"
            f"y=({TITLE_ZONE_H}-text_h)/2:"
            f"line_spacing=10[out]"
        )
    else:
        drawtext = "[v2]null[out]"

    return ";\n    ".join([game, wcam, base, comp1, comp2, drawtext])


# ── Command builder ───────────────────────────────────────────────────────────

def _build_cmd(
    ffmpeg: str,
    input_path: str,
    output_path: str,
    layout: str,
    title: str,
    start: str,
    end: str,
) -> list[str]:
    cmd = [ffmpeg]
    if start:
        cmd += ["-ss", start]
    if end:
        cmd += ["-to", end]
    cmd += ["-i", input_path]
    cmd += [
        "-filter_complex", _build_filter(layout, title),
        "-map", "[out]",
        "-map", "0:a?",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        "-y", output_path,
    ]
    return cmd


# ── Default output path ───────────────────────────────────────────────────────

def _default_output(input_path: str) -> str:
    p = Path(input_path)
    out_dir = p.parent / "edited"
    out_dir.mkdir(parents=True, exist_ok=True)
    return str(out_dir / (p.stem + "_short.mp4"))


# ── Run a single clip ─────────────────────────────────────────────────────────

def run_clip(
    input_path: str,
    output_path: str,
    layout: str,
    title: str,
    start: str,
    end: str,
    ffmpeg: str,
    label: str = "",
) -> bool:
    if not Path(input_path).exists():
        print(f"  ERROR: input not found: {input_path}")
        return False

    if not output_path:
        output_path = _default_output(input_path)

    prefix = f"[{label}] " if label else ""
    print(f"{prefix}{Path(input_path).name} -> {Path(output_path).name}")
    if start or end:
        print(f"  trim: {start or 'start'} -> {end or 'end'}")

    cmd = _build_cmd(ffmpeg, input_path, output_path, layout, title, start, end)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        print(f"  TIMEOUT: ffmpeg took >10 min")
        return False

    if result.returncode != 0:
        print(f"  ERROR:\n{result.stderr[-600:]}")
        return False

    size_mb = Path(output_path).stat().st_size / 1_048_576
    print(f"  done — {size_mb:.1f} MB -> {output_path}")
    return True


# ── Batch mode ────────────────────────────────────────────────────────────────

def run_batch(csv_path: str, ffmpeg: str):
    path = Path(csv_path)
    if not path.exists():
        sys.exit(f"Batch CSV not found: {csv_path}")

    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        sys.exit("CSV is empty or missing headers.")

    required = {"input"}
    missing = required - set(rows[0].keys())
    if missing:
        sys.exit(f"CSV missing required column(s): {missing}")

    print(f"Batch: {len(rows)} clip(s) from {csv_path}\n")
    ok = err = 0
    for i, row in enumerate(rows, 1):
        success = run_clip(
            input_path=row.get("input", "").strip(),
            output_path=row.get("output", "").strip(),
            layout=(row.get("layout", "baka").strip() or "baka"),
            title=row.get("title", "").strip(),
            start=row.get("start", "").strip(),
            end=row.get("end", "").strip(),
            ffmpeg=ffmpeg,
            label=f"{i}/{len(rows)}",
        )
        if success:
            ok += 1
        else:
            err += 1
        print()

    print(f"Batch complete: {ok} succeeded, {err} failed.")


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args():
    p = argparse.ArgumentParser(
        description="Convert OBS recordings to 1080x1920 YouTube Shorts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--batch", metavar="CSV", help="CSV manifest for batch processing")
    p.add_argument("-i", metavar="INPUT", help="Input video file")
    p.add_argument("-t", metavar="TITLE", default="", help="Title text (optional)")
    p.add_argument("-l", metavar="LAYOUT", choices=["baka", "what"], default="baka",
                   help="Layout: baka (default) or what")
    p.add_argument("-s", metavar="START", default="", help="Start time (e.g. 1:00)")
    p.add_argument("-e", metavar="END", default="", help="End time (e.g. 2:00)")
    p.add_argument("-o", metavar="OUTPUT", default="", help="Output file path")
    return p.parse_args()


def main():
    args = parse_args()
    ffmpeg = _find_ffmpeg()

    if args.batch:
        run_batch(args.batch, ffmpeg)
    elif args.i:
        ok = run_clip(
            input_path=args.i,
            output_path=args.o,
            layout=args.l,
            title=args.t,
            start=args.s,
            end=args.e,
            ffmpeg=ffmpeg,
        )
        sys.exit(0 if ok else 1)
    else:
        print("Error: provide -i INPUT or --batch CSV")
        sys.exit(1)


if __name__ == "__main__":
    main()
