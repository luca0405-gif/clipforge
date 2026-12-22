"""Blur-Format und ruhige Gesichtsverfolgung."""
import numpy as np
import pytest

from clipforge.analysis.faces import camera_path
from clipforge.api.schemas import ExportRequest
from clipforge.render import builder
from clipforge.render.captions import STYLES, below_picture, glass_box, group_words
from clipforge.render.preview import sample_segments


@pytest.mark.parametrize("style", STYLES.values(), ids=lambda s: s.id)
def test_captions_sit_below_picture_and_above_tiktok_text(style):
    groups = group_words(sample_segments(), 0, 5, style)
    st = below_picture(style, groups, 1080, 1920, 16 / 9)
    bottom = 1920 * (1 - st.margin_v_ratio)
    assert 1264 + 1080 * style.size_ratio * 1.3 < bottom < 1920 * 0.86
    if style.glass:
        assert glass_box(groups, st, 1080, 1920)["y"] >= 1264


def test_no_room_below_keeps_style_position():
    st = STYLES["beast"]
    assert below_picture(st, group_words(sample_segments(), 0, 5, st), 1920, 1080, 16 / 9) == st


def test_blur_is_default_and_shows_whole_picture():
    assert ExportRequest().layout == "blur"
    assert "[fgsrc]scale=1080:1920:force_original_aspect_ratio=decrease" in builder.video_chain(
        builder.LayoutSpec("blur"), 1920, 1080, 1080, 1920, "[0:v]", "[o]")[0]


def test_tracking_moves_every_frame_and_cuts_on_jumps():
    keys = [{"t": 0, "cx": 0.3, "cy": 0.5}, {"t": 0.5, "cx": 0.4, "cy": 0.5}, {"t": 1.0, "cx": 0.9, "cy": 0.5}]
    cmds = builder._track_cmds(keys, 1920, 1080, 606, 1080, rate=60).splitlines()
    xs = [int(c.split(" x ")[1].split(",")[0]) for c in cmds]
    assert len(cmds) == 61 and max(np.diff(xs[:30])) < 15  # gleichmäßig statt in 12 Stufen pro Sekunde
    assert xs[59] == xs[30] and xs[60] > xs[59] + 400  # Szenenwechsel: springen statt reißschwenken


def test_camera_ignores_jitter_and_outliers():
    v = [0.5, 0.51, 0.49, 0.5, 0.9, 0.5, 0.51, 0.5]
    assert np.ptp(camera_path(v, 0.05)) < 0.02
    cut = camera_path([0.2] * 10 + [0.8] * 10, 0.05)
    assert cut[9] == pytest.approx(0.2) and cut[10] == pytest.approx(0.8)
