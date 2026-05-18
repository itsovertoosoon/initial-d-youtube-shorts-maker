# Initial D SF — YouTube Shorts Maker

Converts edited OBS recordings (1920×1080) into YouTube Shorts (1080×1920).

## Prerequisites

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/download.html) — must be on PATH or installed via WinGet

## Usage

### Single clip

```sh
python make_short.py -i "input.mkv" [-t "Title"] [-l baka|what] [-s 1:00] [-e 2:00] [-o output.mp4]
```

| Flag | Description | Default |
|---|---|---|
| `-i` | Input video file (required) | — |
| `-t` | Title text at top of Short | blank |
| `-l` | Layout: `baka` or `what` | `baka` |
| `-s` | Start time (`1:00`, `65`, `00:01:05`) | beginning |
| `-e` | End time (same formats) | end |
| `-o` | Output path | `{input_dir}/edited/{stem}_short.mp4` |

**Example:**
```sh
python make_short.py \
  -i "C:\Users\mvlou\Videos\exports\baka akina 300814.mkv" \
  -t "BAKA AKINA DOWNHILL" \
  -l baka \
  -s 1:00 -e 2:00
```

### Batch mode

Edit `clips.csv`, then:

```sh
python make_short.py --batch clips.csv
```

CSV columns: `input`, `title`, `layout`, `start`, `end`, `output`
All columns except `input` are optional — leave blank for defaults.

## Layout reference

Two OBS scene layouts are supported, differing by the game capture x-offset:

| Layout | Use when | Game crop x |
|---|---|---|
| `baka` | Left-side OBS scene | 160 |
| `what` | Right-side OBS scene | 196 |

Both layouts use the same webcam crop (x=1442, y=655).

Output canvas:
```
┌─────────────────────┐
│   TITLE (optional)  │  0–290px
├─────────────────────┤
│   GAME CAPTURE      │  290–1340px, full width
├─────────────────────┤
│   WEBCAM            │  1374–1886px, centered
└─────────────────────┘
```

## Font override

If the title font looks wrong, set `FONT_PATH` to any TTF/OTF file:

```sh
FONT_PATH="/path/to/font.ttf" python make_short.py ...
```
