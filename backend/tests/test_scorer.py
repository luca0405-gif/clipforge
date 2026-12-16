import numpy as np

from clipforge.analysis.scorer import find_highlights
from clipforge.analysis.signals import chat_signal, loudness_signal
from clipforge.render.captions import STYLES, build_ass, build_srt, glass_box, group_words


def test_highlights_find_peaks():
    n = 600
    loud = [-40.0] * n
    for c in (100, 300, 500):
        for i in range(c - 3, c + 3):
            loud[i] = -8.0
    hl, score = find_highlights({"loudness": loudness_signal(loud, n)}, n, target_len=30, count=5,
                                scene_cuts=[85.0, 290.0])
    peaks = sorted(h.peak for h in hl)
    assert len(hl) >= 3
    for c in (100, 300, 500):
        assert any(abs(p - c) <= 6 for p in peaks), peaks
    for h in hl:
        assert 12 <= h.end - h.start <= 75


def test_chat_spike_shifted():
    msgs = [{"t": 200 + i * 0.05, "text": "KEKW", "emotes": 1} for i in range(200)]
    msgs += [{"t": float(t), "text": "hi", "emotes": 0} for t in range(0, 600, 5)]
    s = chat_signal(msgs, 600)
    assert 190 <= int(np.argmax(s)) <= 205


def test_captions():
    segs = [{"start": 10, "end": 14, "text": "Hallo das ist ein Test!",
             "words": [{"start": 10 + i * 0.6, "end": 10.5 + i * 0.6, "word": w}
                       for i, w in enumerate(["Hallo", "das", "ist", "ein", "Test!"])]}]
    for st in STYLES.values():
        groups = group_words(segs, 9.0, 15.0, st)
        assert groups and groups[0]["start"] >= 0.9
        ass = build_ass(groups, st, 1080, 1920)
        assert "Dialogue:" in ass and "PlayResY: 1920" in ass
    st = STYLES["glass"]
    groups = group_words(segs, 9.0, 15.0, st)
    box = glass_box(groups, st, 1080, 1920)
    assert box and box["w"] <= 1080 and box["y"] + box["h"] < 1920
    assert "00:00:01,000" in build_srt(groups)
