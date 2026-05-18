"""Tests for FFmpeg filter graph construction."""
import pytest
from make_short import (
    _build_filter,
    LAYOUTS,
    WCAM_X, WCAM_Y, WCAM_W, WCAM_H,
    WCAM_ZONE_W, WCAM_ZONE_H,
    WCAM_OFFSET_X,
    OUT_W, OUT_H,
    GAME_ZONE_Y, GAME_ZONE_H,
    WCAM_ZONE_Y,
    TITLE_ZONE_H,
    TITLE_BG_COLOR,
    LOGO_TITLE_H,
    LOGO_TITLE_SPLIT,
)


# ── Game crop coords ──────────────────────────────────────────────────────────

def test_baka_game_crop():
    lyt = LAYOUTS["baka"]
    f = _build_filter("baka", "")
    expected = f"crop={lyt['game_w']}:{lyt['game_h']}:{lyt['game_x']}:{lyt['game_y']}"
    assert expected in f, f"Expected baka crop '{expected}' in filter"


def test_what_game_crop():
    lyt = LAYOUTS["what"]
    f = _build_filter("what", "")
    expected = f"crop={lyt['game_w']}:{lyt['game_h']}:{lyt['game_x']}:{lyt['game_y']}"
    assert expected in f, f"Expected what crop '{expected}' in filter"


def test_baka_and_what_game_x_differ():
    assert LAYOUTS["baka"]["game_x"] != LAYOUTS["what"]["game_x"]
    assert LAYOUTS["baka"]["game_w"] != LAYOUTS["what"]["game_w"]


# ── Webcam crop coords ────────────────────────────────────────────────────────

def test_webcam_crop_same_for_both_layouts():
    for layout in ("baka", "what"):
        f = _build_filter(layout, "")
        expected = f"crop={WCAM_W}:{WCAM_H}:{WCAM_X}:{WCAM_Y}"
        assert expected in f, f"Expected webcam crop in {layout} filter"


def test_webcam_scaled_to_zone():
    for layout in ("baka", "what"):
        f = _build_filter(layout, "")
        assert f"scale={WCAM_ZONE_W}:{WCAM_ZONE_H}" in f


# ── Canvas and overlay positions ──────────────────────────────────────────────

def test_canvas_is_1080x1920():
    f = _build_filter("baka", "")
    assert f"color=black:s={OUT_W}x{OUT_H}" in f


def test_game_overlaid_at_correct_y():
    f = _build_filter("baka", "")
    assert f"overlay=0:{GAME_ZONE_Y}" in f


def test_webcam_overlaid_at_correct_position():
    f = _build_filter("baka", "")
    assert f"overlay={WCAM_OFFSET_X}:{WCAM_ZONE_Y}" in f


def test_game_scaled_to_full_width():
    for layout in ("baka", "what"):
        f = _build_filter(layout, "")
        assert f"scale={OUT_W}:{GAME_ZONE_H}" in f


# ── Title zone — dark background ──────────────────────────────────────────────

def test_title_bg_drawbox_present():
    f = _build_filter("baka", "")
    assert "drawbox" in f
    assert TITLE_BG_COLOR in f
    assert "t=fill" in f


def test_title_bg_drawbox_covers_title_zone():
    f = _build_filter("baka", "")
    assert f"h={TITLE_ZONE_H}" in f
    assert "y=0" in f


def test_no_blurred_background():
    f = _build_filter("baka", "")
    assert "gblur" not in f
    assert "curves" not in f


# ── Logo in title zone ────────────────────────────────────────────────────────

def test_logo_in_title_zone():
    f = _build_filter("baka", "")
    assert "[logo]" in f


def test_logo_scaled_by_height():
    f = _build_filter("baka", "")
    assert f"scale=-2:{LOGO_TITLE_H}" in f


def test_logo_centered_horizontally():
    f = _build_filter("baka", "")
    assert "x=(W-w)/2" in f


def test_logo_centered_in_upper_split():
    f = _build_filter("baka", "")
    assert f"({LOGO_TITLE_SPLIT}-h)/2" in f


# ── No accent line ────────────────────────────────────────────────────────────

def test_no_accent_line():
    f = _build_filter("baka", "")
    assert "#C41230" not in f


def test_wcam_zone_is_flush_below_game():
    assert WCAM_ZONE_Y == GAME_ZONE_Y + GAME_ZONE_H


# ── Title / no-title ──────────────────────────────────────────────────────────

def test_no_title_uses_null_filter():
    f = _build_filter("baka", "")
    assert "null[out]" in f
    assert "drawtext" not in f


def test_title_uses_drawtext():
    f = _build_filter("baka", "BAKA AKINA")
    assert "drawtext" in f
    assert "BAKA AKINA" in f
    assert "null[out]" not in f


def test_title_y_position_below_logo_split():
    f = _build_filter("baka", "TEST")
    assert f"{LOGO_TITLE_SPLIT}+({TITLE_ZONE_H}-{LOGO_TITLE_SPLIT}-text_h)/2" in f


# ── Layout constants sanity checks ────────────────────────────────────────────

def test_zones_add_up():
    """Title + game + webcam + safe zone = 1920."""
    safe_zone = OUT_H - (WCAM_ZONE_Y + WCAM_ZONE_H)
    total = TITLE_ZONE_H + GAME_ZONE_H + WCAM_ZONE_H + safe_zone
    assert total == OUT_H, f"Zones sum to {total}, expected {OUT_H}"
    assert WCAM_ZONE_Y == GAME_ZONE_Y + GAME_ZONE_H, "No gap between game and webcam"
    assert safe_zone >= 150, f"YouTube safe zone should be ≥150px, got {safe_zone}"


def test_webcam_centered():
    assert WCAM_OFFSET_X == (OUT_W - WCAM_ZONE_W) // 2


def test_logo_split_within_title_zone():
    assert 0 < LOGO_TITLE_SPLIT < TITLE_ZONE_H, \
        f"LOGO_TITLE_SPLIT={LOGO_TITLE_SPLIT} should be between 0 and {TITLE_ZONE_H}"
