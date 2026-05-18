"""Tests for layout auto-detection from filenames."""
import pytest
from make_short import detect_layout


# ── Positive detection ────────────────────────────────────────────────────────

@pytest.mark.parametrize("filename", [
    "baka akina 300814.mkv",
    "baka_run.mp4",
    "BAKA SOMETHING.mkv",       # case-insensitive
    "my_baka_clip.mp4",         # embedded in longer stem
])
def test_detects_baka(filename):
    assert detect_layout(filename) == "baka"


@pytest.mark.parametrize("filename", [
    "what 220611.mp4",
    "what akagi 220792.mp4",
    "what akina wet 301886.mp4",
    "WHAT AKAGI.mp4",           # case-insensitive
    "run_what_final.mkv",       # embedded
])
def test_detects_what(filename):
    assert detect_layout(filename) == "what"


# ── Ambiguous / unknown filenames ─────────────────────────────────────────────

@pytest.mark.parametrize("filename", [
    "reverse swallow RHOD.mp4",
    "dusk usui 248486.mp4",
    "jinro akagi 224946.mp4",
    "slk r32 tsuchi 251836.mp4",
    "clip001.mp4",
    "recording.mkv",
])
def test_returns_none_for_unknown(filename):
    assert detect_layout(filename) is None


# ── Path objects / full paths ─────────────────────────────────────────────────

def test_works_with_full_path():
    assert detect_layout(r"C:\Users\mvlou\Videos\exports\baka akina 300814.mkv") == "baka"
    assert detect_layout(r"C:\Users\mvlou\Videos\exports\what 220611.mp4") == "what"
    assert detect_layout(r"C:\Users\mvlou\Videos\exports\edited\reverse swallow RHOD.mp4") is None
