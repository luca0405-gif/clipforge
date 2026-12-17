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


def test_caption_presets_animations_and_options():
    from clipforge.render.captions import ANIMATIONS, FONTS, customize, hex_to_ass, resolve_style
    from clipforge.render.preview import sample_segments

    segs = sample_segments()
    assert hex_to_ass("#FF8000") == "&H000080FF" and hex_to_ass("nope") is None
    for st in STYLES.values():
        assert st.font in FONTS
        groups = group_words(segs, 0, 5, st)
        for anim in ANIMATIONS:
            ass = build_ass(groups, st, 1080, 1920, animation=anim)
            assert "Dialogue:" in ass and FONTS[st.font].ass in ass
    # Anpassungen
    st = customize(STYLES["bold"], {"font": "anton", "color": "#00FF00", "size": 1.5, "position": 0.5,
                                    "uppercase": False, "max_words": 1, "font_bad": 1})
    assert st.font == "anton" and st.primary == "&H0000FF00" and st.max_words == 1 and not st.uppercase
    assert abs(st.size_ratio - STYLES["bold"].size_ratio * 1.5) < 1e-9 and abs(st.margin_v_ratio - 0.5) < 1e-9
    assert all(len(g["words"]) == 1 for g in group_words(segs, 0, 5, st))
    assert customize(STYLES["bold"], {"font": "comic-sans", "color": "red"}) == STYLES["bold"]
    assert resolve_style({"captions": "none"}) is None and resolve_style({"captions": "neon"}).glow
    # Box-Stil: eigene Box-Ebene; Neon: Glow-Ebene; Typewriter: Buchstaben einzeln
    box_ass = build_ass(group_words(segs, 0, 5, STYLES["box"]), STYLES["box"], 1080, 1920)
    assert "Style: Box" in box_ass and ",Box,," in box_ass
    assert "\\blur" in build_ass(group_words(segs, 0, 5, STYLES["neon"]), STYLES["neon"], 1080, 1920)
    tw = build_ass(group_words(segs, 0, 5, STYLES["typewriter"]), STYLES["typewriter"], 1080, 1920)
    assert tw.count("\\t(") > 20


def test_caption_preview_endpoint(client):
    info = client.get("/api/caption-styles").json()
    assert len(info["styles"]) >= 12 and "typewriter" in info["animations"] and len(info["fonts"]) >= 9
    r = client.get("/api/caption-preview", params={"style": "beast", "opts": '{"color": "#FF0000"}', "tile": True})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content[:2] == b"\xff\xd8"
    assert client.get("/api/caption-preview", params={"style": "nope"}).status_code >= 400
    assert client.get("/api/caption-preview", params={"style": "glass", "opts": '{"color": "red"}'}).status_code in (400, 422)
