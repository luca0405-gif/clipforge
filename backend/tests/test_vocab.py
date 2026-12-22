"""Streamer-Wörter: verhörten Slang ersetzen, aber nie etwas erfinden."""
import pytest

from clipforge.analysis import vocab


def segs(text: str, p: float = 0.5, step: float = 0.4, **probs: float) -> list[dict]:
    ws = [{"start": i * step, "end": i * step + 0.3, "word": f" {w}", "p": probs.get(w.strip(".,!?"), p)}
          for i, w in enumerate(text.split())]
    return [{"start": 0, "end": len(ws) * step, "text": text, "words": ws}]


def fused(base: list[dict], boosted: list[dict], channel: str = "marli") -> str:
    out = vocab.fuse(base, boosted, vocab.words_for(channel, "de"))
    words = [w for s in out for w in s["words"]]
    assert all(a["end"] <= b["start"] for a, b in zip(words, words[1:], strict=False))
    assert " ".join(s["text"] for s in out) == "".join(w["word"] for w in words).strip()
    return "".join(w["word"] for w in words).strip()


@pytest.mark.parametrize("heard, boosted, want", [
    ("Das war ein Kreschaut, oder?", "Das war ein Crashout, oder?", "Das war ein Crashout, oder?"),
    ("Der Rohhart ist da", "Der Rohat ist da", "Der Rohat ist da"),
    ("Was macht Koni hier", "Was macht Kony hier", "Was macht Kony hier"),
])
def test_misheard_words_are_corrected(heard, boosted, want):
    assert fused(segs(heard), segs(boosted, p=0.9)) == want


def test_two_words_become_one():
    base = segs("voller Crash aut Alter")
    boosted = [{"start": 0, "end": 2, "text": "", "words": [
        {"start": 0, "end": 0.3, "word": " voller", "p": 0.9}, {"start": 0.4, "end": 1.1, "word": " Crashout", "p": 0.9},
        {"start": 1.2, "end": 1.5, "word": " Alter", "p": 0.9}]}]
    assert fused(base, boosted) == "voller Crashout Alter"


@pytest.mark.parametrize("heard, boosted", [
    ("Komm wir gehen jetzt", "Komm Rohat wir gehen jetzt Kony Marli"),  # reine Einfügungen
    ("Wir gehen nach Hause", "Wir gehen nach Rohat"),  # klingt nicht ähnlich
    ("Komm wir gehen", "Marli, Kony, Rohat, Redo"),  # Liste nachgeplappert
    ("Die sind schon da", "Die Sid schon da"),  # kurzer Name statt Alltagswort
    ("Das war mehr als gut", "Das war Mert als gut"),  # Alltagswort klingt nur ungefähr so
    ("Komm wir gehen heute", "Komm wir laufen heute"),  # kein Listenwort
])
def test_never_invents_words(heard, boosted):
    assert fused(segs(heard, sind=0.7, mehr=0.8), segs(boosted, p=0.95), next(
        (c for w, c in (("Sid", "sidneyeweka"), ("Mert", "eliasn97")) if w in boosted), "marli")) == heard


def test_confident_or_distant_words_stay():
    assert fused(segs("Der Kohl ist da", Kohl=0.97), segs("Der Kony ist da", p=0.98)) == "Der Kohl ist da"
    late = segs("Was macht Kony hier", p=0.9)
    for w in late[0]["words"]:
        w["start"] += 3
        w["end"] += 3
    assert fused(segs("Was macht Koni hier"), late) == "Was macht Koni hier"
    assert vocab.fuse([], segs("Marli"), ["Marli"]) == []


def test_lists_per_channel():
    assert "Driton" in vocab.words_for("CoachLimTV", "de") and "Driton" not in vocab.words_for("marli", "de")
    assert "Digga" in vocab.words_for("irgendwer", None) and vocab.words_for("irgendwer", "en") == []
    # faster-whisper schneidet nach 223 Token ab und braucht Platz zum Schreiben (Issue 1759)
    assert all(len(", ".join(vocab.words_for(c, "de"))) < 420 for c in vocab.CHANNELS)


def test_learns_from_corrections(client):
    assert vocab.learn("Marli", segs("Der Schmetzo kommt gleich"), segs("Der Schmedzo kommt gleich")) == ["Schmedzo"]
    assert vocab.words_for("marli", "de")[0] == "Schmedzo" and "Schmedzo" not in vocab.words_for("eliasn97", "de")
    # Neu eingefügt, ganz anders oder schon bekannt: nicht lernen
    assert vocab.learn("marli", segs("Der kommt"), segs("Der Gustav kommt")) == []
    assert vocab.learn("marli", segs("Der Hund kommt"), segs("Der Präsident kommt")) == []
    assert vocab.learn("marli", segs("Der Rohhart kommt"), segs("Der Rohat kommt")) == []


def test_second_pass_uses_list_and_survives_failure(client, monkeypatch, tmp_path):
    from types import SimpleNamespace

    import clipforge.render.pipeline as pipeline
    from clipforge.core.errors import ClipError, ErrorCode

    calls = []

    def fake(src, dur, **kw):
        calls.append(kw.get("hotwords"))
        if kw.get("hotwords") and broken:
            raise ClipError(ErrorCode.TRANSCRIBE_FAILED, "x")
        return {"language": "de", "segments": segs("Was macht Kony hier", p=0.9) if kw.get("hotwords")
                else segs("Was macht Koni hier")}

    monkeypatch.setattr(pipeline, "run_ffmpeg", lambda *a, **k: None)
    monkeypatch.setattr(pipeline, "transcribe", fake)
    ctx = SimpleNamespace(sub=lambda *a: None, check_cancel=None)
    proj = SimpleNamespace(id="v", url="u", channel="marli")
    clip = SimpleNamespace(id="c", start=0.0, end=5.0)
    for broken, want in (  # noqa: B007 – fake() liest broken
            (False, " Kony"), (True, " Koni")):
        out = pipeline._range_transcript(proj, clip, ctx, 0, 1, device="cpu", model="large-v3")
        assert out[0]["words"][2]["word"] == want
    assert calls[0] is None and "Kony" in calls[1] and len(calls) == 4


def test_known_channels_are_german(client, monkeypatch):
    import json

    import clipforge.render.pipeline as pipeline
    from clipforge.core.paths import project_dir
    from clipforge.db.models import Clip, Project

    used = []
    monkeypatch.setattr(pipeline, "_range_transcript", lambda *a, **kw: used.append(kw["language"]) or [])
    for channel in ("NiklasWilson", "someone"):
        p = Project(id=channel, url="u", platform="twitch", kind="clip", channel=channel)
        (project_dir(p.id) / "transcript.json").write_text(json.dumps(
            {"device": "vulkan", "model": "large-v3-turbo", "language": "en", "segments": []}))
        pipeline._clip_transcript(p, Clip(project_id=p.id, start=0, end=9), None, 0, 1)
    assert used == ["de", "en"]
