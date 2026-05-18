#!/usr/bin/env python3
"""
IDSF YouTube Shorts Generator
Converts 1920x1080 OBS recordings into 1080x1920 YouTube Shorts.

Single clip:
  python make_short.py -i input.mkv [-t "Title"] [-l baka|what] [-s 1:00] [-e 2:00] [-o out.mp4]

Batch:
  python make_short.py --batch clips.csv

Debug (inspect crop regions on a source frame):
  python make_short.py -i input.mkv -l baka --debug-frame 1:30
"""

import argparse
import csv
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ── Layout crop coordinates (measured from 1920x1080 OBS source) ──────────────

LAYOUTS = {
    "baka": {"game_x": 161, "game_w": 1179, "game_y": 60, "game_h": 949},
    "what": {"game_x": 196, "game_w": 1123, "game_y": 60, "game_h": 956},
}

# Webcam: crop of raw video content only (border baked into crop coordinates)
WCAM_X, WCAM_Y, WCAM_W, WCAM_H = 1467, 640, 431, 398

# ── Output canvas — 1080x1920 Shorts ─────────────────────────────────────────
#
#  y=   0..190   Logo zone — dark bg + IDSF logo centered
#  y= 190..410   Text band — 220px, space for two rows of title text overlay
#  y= 410..1290  Game capture — full bleed 1080px wide
#  y=1290..1760  Webcam — 470px tall × 509px wide, centered
#  y=1760..1920  YouTube UI safe zone (160px)

OUT_W, OUT_H = 1080, 1920
LOGO_ZONE_H   = 190
TITLE_ZONE_H  = 410                              # logo zone + text band
GAME_ZONE_Y   = 410
GAME_ZONE_H   = 880
WCAM_ZONE_Y   = GAME_ZONE_Y + GAME_ZONE_H       # 1290 — flush, no gap
WCAM_ZONE_H   = 470
WCAM_ZONE_W   = 509                              # 470 * (431/398), maintains aspect ratio
WCAM_OFFSET_X = (OUT_W - WCAM_ZONE_W) // 2      # 285px — centered

# ── Title zone — logo + text ──────────────────────────────────────────────────

TITLE_BG_COLOR   = "#0d0000"   # near-black dark red — subtle brand warmth
LOGO_TITLE_H     = 160         # logo scale height in logo zone (auto-width)
LOGO_TITLE_SPLIT = LOGO_ZONE_H # logo centered in y=0..190, text band is y=190..360

# ── Logo asset ────────────────────────────────────────────────────────────────

LOGO_PATH = Path(__file__).parent / "assets" / "logo.png"


# ── Layout auto-detection ─────────────────────────────────────────────────────

def detect_layout(path: str) -> str | None:
    """Infer layout from filename keywords. Returns 'baka', 'what', or None."""
    stem = Path(path).stem.lower()
    if "baka" in stem:
        return "baka"
    if "what" in stem:
        return "what"
    return None


# ── Frame-based layout detection ──────────────────────────────────────────────
#
# The OBS scene fills non-game areas with a grayscale manga art background.
# The game window itself is colorful (greens, teals, road colors).
#
# Discriminating strip: x=161..196, y=200..800
#   baka (game_x=161): strip is INSIDE the game window → higher chroma than reference
#   what (game_x=196): strip is OUTSIDE the game window → same near-zero chroma as reference
#
# Reference strip (x=50..130) is always manga art in both layouts — used as baseline.
# Detection: if strip_chroma - ref_chroma > MARGIN → baka; else → what
# Frames with no signal (dark cutscene, black frame) are skipped (both strips ≈ 0).

_DISC_X1, _DISC_X2 = 161, 196   # discriminating strip x bounds
_REF_X1,  _REF_X2  = 50,  130   # reference strip (always manga art)
_DISC_Y1, _DISC_Y2 = 200, 800   # sample mid-frame vertically
_CHROMA_MARGIN     = 0.04        # strip must exceed ref by this much to vote baka
_MIN_REF_SIGNAL    = 0.002       # skip frames where even the ref is completely dark


def _mean_chroma(img_crop) -> float:
    """Mean chroma (max-min of RGB channels) across all pixels, 0..1 scale."""
    w, h = img_crop.size
    total = 0
    for y in range(h):
        for x in range(w):
            r, g, b = img_crop.getpixel((x, y))
            total += max(r, g, b) - min(r, g, b)
    return total / (w * h * 255)


def detect_layout_from_frame(path: str, ffmpeg: str) -> str | None:
    """
    Extract frames at multiple timestamps, compare the discriminating strip to a
    reference manga-art strip, and return 'baka', 'what', or None on failure.
    Uses majority vote across up to 5 timestamps for robustness.
    """
    try:
        from PIL import Image
    except ImportError:
        return None  # Pillow not available — skip frame detection

    import os
    votes: list[str] = []
    for timestamp in ("2", "5", "10", "20", "30"):
        fd, tmp_path = tempfile.mkstemp(suffix=".png")
        try:
            os.close(fd)
            cmd = [ffmpeg, "-ss", timestamp, "-i", path,
                   "-vframes", "1", "-y", tmp_path]
            result = subprocess.run(cmd, capture_output=True, timeout=15)
            if result.returncode != 0:
                continue
            img = Image.open(tmp_path).convert("RGB")
            strip = img.crop((_DISC_X1, _DISC_Y1, _DISC_X2, _DISC_Y2))
            ref   = img.crop((_REF_X1,  _DISC_Y1, _REF_X2,  _DISC_Y2))
            strip_chroma = _mean_chroma(strip)
            ref_chroma   = _mean_chroma(ref)
            # Skip completely dark frames (black cutscene, loading screen)
            if strip_chroma < _MIN_REF_SIGNAL and ref_chroma < _MIN_REF_SIGNAL:
                continue
            diff = strip_chroma - ref_chroma
            votes.append("baka" if diff > _CHROMA_MARGIN else "what")
        except Exception:
            continue
        finally:
            try:
                Path(tmp_path).unlink()
            except FileNotFoundError:
                pass

    if not votes:
        return None
    return max(set(votes), key=votes.count)  # majority vote


def _resolve_layout(layout: str | None, input_path: str, ffmpeg: str | None = None) -> str:
    """Return a resolved layout name, auto-detecting if needed, or exit with an error."""
    if layout:
        return layout
    detected = detect_layout(input_path)
    if detected:
        print(f"  layout: auto-detected '{detected}' from filename")
        return detected
    if ffmpeg:
        print(f"  layout: filename has no keyword — analyzing video frames...")
        detected = detect_layout_from_frame(input_path, ffmpeg)
        if detected:
            print(f"  layout: auto-detected '{detected}' from frame analysis")
            return detected
    name = Path(input_path).name
    sys.exit(
        f"Cannot auto-detect layout for '{name}'.\n"
        f"Add -l baka or -l what to specify explicitly."
    )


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
    gx, gw, gy, gh = lyt["game_x"], lyt["game_w"], lyt["game_y"], lyt["game_h"]

    steps = []

    # 1. Game footage — full bleed, scaled to canvas width
    steps.append(
        f"[0:v]crop={gw}:{gh}:{gx}:{gy},"
        f"scale={OUT_W}:{GAME_ZONE_H}[game]"
    )

    # 2. Webcam
    steps.append(
        f"[0:v]crop={WCAM_W}:{WCAM_H}:{WCAM_X}:{WCAM_Y},"
        f"scale={WCAM_ZONE_W}:{WCAM_ZONE_H}[wcam]"
    )

    # 3. Black canvas
    steps.append(f"color=black:s={OUT_W}x{OUT_H}:r=60[base]")

    # 4. Dark red title zone background + subtle divider between logo and text band
    steps.append(
        f"[base]drawbox=x=0:y=0:w={OUT_W}:h={TITLE_ZONE_H}"
        f":color={TITLE_BG_COLOR}:t=fill,"
        f"drawbox=x=0:y={LOGO_ZONE_H}:w={OUT_W}:h=1"
        f":color=#2a0505:t=fill[v_titlebg]"
    )

    # 5. Logo — centered in upper portion of title zone
    #    scale=-2:LOGO_TITLE_H → auto-width, LOGO_TITLE_H px tall
    #    overlay x centers horizontally; y centers within 0..LOGO_TITLE_SPLIT
    steps.append(f"[1:v]scale=-2:{LOGO_TITLE_H}[logo]")
    steps.append(
        f"[v_titlebg][logo]overlay=x=(W-w)/2:y=({LOGO_TITLE_SPLIT}-h)/2[v_title]"
    )

    # 6. Game footage below title zone (flush — no gap)
    steps.append(f"[v_title][game]overlay=0:{GAME_ZONE_Y}[v1]")

    # 7. Webcam centered below game zone
    steps.append(f"[v1][wcam]overlay={WCAM_OFFSET_X}:{WCAM_ZONE_Y}[v2]")

    # 8. Title text (if provided) centered in lower band of title zone, or passthrough
    if title:
        font = _resolve_font()
        if font:
            escaped_font = font.replace(":", "\\:")
            fontfile_clause = f"fontfile='{escaped_font}':"
        else:
            fontfile_clause = ""
        safe_title = title.replace("\\", "\\\\").replace("'", "\\'")
        text_y = f"{LOGO_TITLE_SPLIT}+({TITLE_ZONE_H}-{LOGO_TITLE_SPLIT}-text_h)/2"
        steps.append(
            f"[v2]drawtext="
            f"text='{safe_title}':"
            f"{fontfile_clause}"
            f"fontcolor=white:"
            f"fontsize=56:"
            f"x=(w-text_w)/2:"
            f"y={text_y}:"
            f"line_spacing=8[out]"
        )
    else:
        steps.append("[v2]null[out]")

    return ";\n    ".join(steps)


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
    cmd += ["-i", str(LOGO_PATH)]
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


# ── Debug frame ───────────────────────────────────────────────────────────────

def debug_frame(ffmpeg: str, input_path: str, layout: str | None, timestamp: str):
    """Extract a single frame with crop region boxes drawn on it."""
    p = Path(input_path)
    if not p.exists():
        print(f"ERROR: input not found: {input_path}")
        sys.exit(1)

    layout = _resolve_layout(layout, input_path)
    lyt = LAYOUTS[layout]
    gx, gw, gy, gh = lyt["game_x"], lyt["game_w"], lyt["game_y"], lyt["game_h"]
    out_png = p.parent / f"{p.stem}_debug_{layout}.png"

    vf = (
        f"drawbox=x={gx}:y={gy}:w={gw}:h={gh}:color=blue@0.6:t=4,"
        f"drawbox=x={WCAM_X}:y={WCAM_Y}:w={WCAM_W}:h={WCAM_H}:color=red@0.6:t=4"
    )

    cmd = [ffmpeg, "-ss", timestamp, "-i", input_path,
           "-vframes", "1", "-vf", vf, "-y", str(out_png)]

    print(f"Extracting debug frame at {timestamp} ({layout} layout)...")
    print(f"  Blue box = game crop  |  Red box = webcam crop")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        print(f"ERROR:\n{result.stderr[-400:]}")
        sys.exit(1)
    print(f"  Saved: {out_png}")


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
    layout: str | None,
    title: str,
    start: str,
    end: str,
    ffmpeg: str,
    label: str = "",
) -> bool:
    if not Path(input_path).exists():
        print(f"  ERROR: input not found: {input_path}")
        return False

    if not LOGO_PATH.exists():
        sys.exit(
            f"Logo not found: {LOGO_PATH}\n"
            f"Place the IDSF logo PNG at assets/logo.png to continue."
        )

    if not output_path:
        output_path = _default_output(input_path)

    layout = _resolve_layout(layout, input_path, ffmpeg)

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
            layout=(row.get("layout", "").strip() or None),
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
    p.add_argument("--debug-frame", metavar="TIMESTAMP",
                   help="Extract a frame with crop boxes drawn on it (e.g. 1:30). "
                        "Requires -i.")
    p.add_argument("-i", metavar="INPUT", help="Input video file")
    p.add_argument("-t", metavar="TITLE", default="", help="Title text (optional)")
    p.add_argument("-l", metavar="LAYOUT", choices=["baka", "what"], default=None,
                   help="Layout: baka or what (auto-detected from filename if omitted)")
    p.add_argument("-s", metavar="START", default="", help="Start time (e.g. 1:00)")
    p.add_argument("-e", metavar="END", default="", help="End time (e.g. 2:00)")
    p.add_argument("-o", metavar="OUTPUT", default="", help="Output file path")
    return p.parse_args()


def main():
    args = parse_args()
    ffmpeg = _find_ffmpeg()

    if args.debug_frame:
        if not args.i:
            print("Error: --debug-frame requires -i INPUT")
            sys.exit(1)
        debug_frame(ffmpeg, args.i, args.l, args.debug_frame)
    elif args.batch:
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
        print("Error: provide -i INPUT, --batch CSV, or --debug-frame TIMESTAMP")
        sys.exit(1)


if __name__ == "__main__":
    main()
