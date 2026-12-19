"""YuNet-Gesichtserkennung, Reaktionen im Ton und KI-Auswahl nach Inhalt."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import wait_job

from clipforge.analysis import ai_select, audio_events, faces
from clipforge.analysis.scorer import Highlight, find_highlights
from clipforge.analysis.signals import reaction_signal
from clipforge.analysis.virality import score_clip
from clipforge.core.config import Settings, reset_settings

SEGS = [{"start": i * 5.0, "end": i * 5.0 + 4.5, "text": f"Satz {i}", "words": []} for i in range(40)]


def test_yunet_is_used_and_handles_changing_sizes():
    det = faces._Detector()
    assert det.kind == "yunet"
    for h, w in ((480, 854), (270, 480)):
        assert det.detect(np.zeros((h, w, 3), dtype=np.uint8)) == []


def test_group_probs_and_count():
    g = audio_events.group_probs([("Laughter", 0.7), ("Giggle", 0.6), ("Speech", 0.9), ("Yell", 0.3)])
    assert g == {"laugh": 1.0, "scream": 0.3, "cheer": 0.0}
    assert audio_events.count_events([0, 0.5, 0.5, 0, 0.9, 0], 0, 6) == 2
    assert audio_events.count_events([], 0, 6) == 0


def test_reaction_finds_quiet_laugh():
    """Ein Lacher ohne Lautstärke-Ausschlag muss einen Vorschlag auslösen."""
    ev = {"laugh": [0.0] * 200, "scream": [], "cheer": []}
    ev["laugh"][120:126] = [0.8] * 6
    hl, _ = find_highlights({"loudness": np.zeros(200, np.float32), "reaction": reaction_signal(ev, 200)}, 200)
    assert any(h.start <= 122 <= h.end and "Lachen/Schreie/Jubel" in h.reasons for h in hl)


def test_emotion_counts_audio_without_double_counting():
    curve = np.full(60, 0.5, np.float32)
    ev = {"laugh": [0.0] * 10 + [0.9] * 3 + [0.0] * 47}
    none = score_clip(0, 30, curve, None, None)
    only_audio = score_clip(0, 30, curve, None, None, events=ev)
    assert "emotion" not in none["parts"] and only_audio["parts"]["emotion"] == 0.5
    segs = [{"start": 10, "end": 11, "text": "haha", "words": [{"start": 10, "end": 11, "word": "haha"}]}]
    both = score_clip(0, 30, curve, None, segs, events=ev)
    assert both["parts"]["emotion"] == 0.5 and "im Ton" in both["details"]["emotion"]


def test_ai_picks_are_validated():
    def p(a, b, s):
        return ai_select.Pick(first=a, last=b, score=s, title="T", reason="R")
    hl = ai_select.to_highlights([p(0, 4, 90), p(1, 4, 80), p(10, 39, 99), p(38, 99, 99), p(9, 5, 99), p(39, 39, 70)],
                                 SEGS, 200, min_len=12, max_len=75, count=10)
    assert [h.score for h in hl] == [0.9, 0.7]  # Überlappung, zu lang, unbekannte und verdrehte Nummern fallen raus
    assert hl[0].start == 0 and abs(hl[0].end - 24.9) < 0.01
    assert all(12 <= h.end - h.start <= 75 and h.end <= 200 for h in hl)


def test_merge_prefers_ai_and_fills_up():
    ai = [Highlight(10, 40, 25, 0.9, ["KI: gut"], "A")]
    measured = [Highlight(12, 38, 20, 0.8, ["Lautstärke-Peak"]), Highlight(100, 130, 110, 0.7, []), Highlight(150, 180, 160, 0.2, [])]
    res = ai_select.merge(ai, measured, 2)
    assert [h.start for h in res] == [10, 100] and "Lautstärke-Peak" in res[0].reasons


def test_long_transcripts_are_limited():
    segs = [{"start": float(i), "end": i + 1.0, "text": "x"} for i in range(5000)]
    score = np.zeros(5000)
    score[3000] = 1
    idx = ai_select.choose_segments(segs, score, 500)
    assert len(idx) <= 500 and 3000 in idx and idx == sorted(idx)


def test_select_parses_claude_answer(tmp_path, monkeypatch):
    import anthropic
    sent = {}

    def create(**kw):
        sent.update(kw)
        clips = [{"first": 2, "last": 6, "score": 88, "title": "Pointe", "reason": "Wendung"},
                 {"first": 1, "last": 3, "score": 999, "title": "x", "reason": "x"}]
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps({"clips": clips}))])

    monkeypatch.setattr(anthropic, "Anthropic", lambda **_: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))))
    reset_settings(Settings(data_dir=tmp_path))
    try:
        assert not ai_select.enabled()  # kostet Geld → ohne Zustimmung aus
        ev = {"laugh": [0.0] * 10 + [0.9] * 3}
        hl = ai_select.select(SEGS, np.zeros(200), 200, ev, title="V", count=5, min_len=12, max_len=75)
    finally:
        reset_settings(None)
    assert len(hl) == 1 and hl[0].reasons == ["KI: Wendung"]
    assert "2 (10s) [Lachen] Satz 2" in sent["messages"][0]["content"]


@pytest.mark.parametrize("broken", ["events", "ai"])
def test_analysis_survives_failures(client, sample_video, monkeypatch, broken):
    """Ohne Netz/Modell/API-Schlüssel muss die Analyse trotzdem Highlights liefern."""
    import clipforge.jobs.handlers as h
    from clipforge.core.config import get_settings

    def boom(*a, **k):
        raise RuntimeError("kein Netz")

    if broken == "events":
        get_settings().audio_events = True
        monkeypatch.setattr(h, "detect_events", boom)
    else:
        get_settings().ai_highlights = "claude"
        monkeypatch.setattr(h, "transcribe", lambda *a, **k: {"segments": SEGS[:10], "device": "cpu", "language": "de"})
        monkeypatch.setattr(h.ai_select, "select", boom)
    pid = client.post("/api/projects", json={"url": str(sample_video), "analyze_options": {
        "transcribe": broken == "ai", "scenes": False}}).json()["id"]
    wait_job(client, lambda js: any(j["kind"] == "analyze" and j["status"] in ("done", "error") for j in js), 60)
    assert client.get(f"/api/projects/{pid}").json()["status"] == "analyzed"
    assert len(client.get(f"/api/projects/{pid}/clips").json()) >= 1
    assert bool(client.get(f"/api/projects/{pid}/analysis").json()["ai_note"]) == (broken == "ai")
