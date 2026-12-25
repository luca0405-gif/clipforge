"""Wörter der Streamer für die Spracherkennung: Namen, Spitznamen und Slang, die Whisper sonst gern verhört.

Whisper bekommt die Liste als „hotwords“. Allein ist das riskant: Es kann dann Listenwörter schreiben, die niemand gesagt
hat (SYSTRAN/faster-whisper#1356), und die Wortzeiten verrutschen (#853). Darum gilt immer der Text des Durchlaufs OHNE
Liste, und fuse() übernimmt aus dem zweiten Durchlauf nur einzelne Listenwörter, und nur dort, wo zur selben Zeit schon
ein ähnlich klingendes, nicht sicher erkanntes Wort stand. Hinzugefügt wird nie etwas.

Quellen (abgerufen 22.12.2026): Clip- und Stream-Titel der Kanäle auf twitchmetrics.net, Porträts und News auf
earlygame.com (u. a. „wer-ist-eliasn97“, „sidneyeweka-vermoegen…“, „…solution-schwaermt-von-krokoboss“) sowie dort die
„Jugendwörter 2026“. Nur belegte Wörter eintragen.
"""
from __future__ import annotations

import json
import logging
import re
from difflib import SequenceMatcher
from pathlib import Path

from ..core.config import get_settings

log = logging.getLogger("clipforge.vocab")

# Bewusst nicht dabei, obwohl belegt: Wörter, die Whisper ohnehin kennt (Käse, Panne, Statement), und Namen, die fast wie
# Alltagswörter klingen (VAR/war, Truppe/Gruppe, Veni/wenig, Reaction/Reaktion). Sie würden mehr verfälschen als retten.

# Jugendwörter 2026 und Begriffe aus den Titeln mehrerer Kanäle
SLANG = ("Crashout", "Digga", "Ragebait", "Jumpscare", "Subathon", "GOTY", "E-Date")

# Kanal (Twitch-Login) → Namen und Ausdrücke aus dem Umfeld
CHANNELS: dict[str, tuple[str, ...]] = {
    "marli": ("Marli", "Kony", "Rohat", "Redo", "Schnedo", "Yakary", "Kheir", "Bengalo", "Honeypuu", "Eli", "Sidney",
              "Willy", "TwitchTok"),
    "coachlim": ("Coach", "Lim", "Kony", "Mert", "Driton", "Rohat", "Marli", "Eli", "Kroko", "KrokoBoss", "Flashbang"),
    "sidneyeweka": ("Sidney", "Sid", "Eli", "Willy", "Marli", "Kony", "Rohat", "Umut", "Mbappé", "Hardyboyz", "Padel",
                    "Elevate", "Vitavate", "Watchparty"),
    "eliasn97": ("Eli", "Eligella", "Sid", "Sidney", "Willy", "Mert", "Rohat", "Kroko", "KrokoBoss", "Danny", "Musti",
                 "Marli", "Rumathra", "Putellas", "Icon", "Delay", "Elevate", "Vitavate", "Realtalk", "Craftattack"),
    "niklaswilson": ("Willy", "Wilson", "Eli", "Sidney", "Rohat", "Mert", "Kony", "Fibii", "Jussef", "Reved", "Omid",
                     "Arnautović", "Bausa", "Roadrage"),
}
ALIASES = {"coachlimtv": "coachlim"}
MAX_LEARNED = 30


def _channel(name: str) -> str:
    key = re.sub(r"[^a-z0-9_]", "", (name or "").lower())
    return ALIASES.get(key, key)


def language_for(channel: str) -> str:
    """Feste Sprache bekannter Kanäle. Bei 30 s Ton mit englischen Sätzen rät Whisper sonst Englisch und übersetzt."""
    return "de" if _channel(channel) in CHANNELS else ""


def _norm(word: str) -> str:
    return re.sub(r"[^\w]", "", word.lower())


def _learned_file() -> Path:
    return get_settings().data_dir / "learned_words.json"


def _learned() -> dict[str, list[str]]:
    try:
        data = json.loads(_learned_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def words_for(channel: str, language: str | None) -> list[str]:
    """Wortliste eines Kanals, eigene Korrekturen zuerst. Deutscher Slang nur, wenn nicht eine andere Sprache feststeht."""
    key = _channel(channel)
    words = [*reversed(_learned().get(key, [])), *CHANNELS.get(key, ())]
    if (language or "de") == "de":
        words += SLANG
    return list(dict.fromkeys(words))


def _sound(word: str) -> str:
    """Grober Klangschlüssel: „Krescherut“ und „Crashout“ sollen sich ähnlich sein."""
    s = _norm(word)
    for a, b in (("tsch", "x"), ("sch", "x"), ("sh", "x"), ("ch", "x"), ("ck", "k"), ("ph", "f"), ("th", "t"),
                 ("ie", "i"), ("ee", "i"), ("ou", "au"), ("ä", "e"), ("ö", "o"), ("ü", "u"), ("é", "e"), ("ć", "x"), ("ß", "s"),
                 ("c", "k"), ("q", "k"), ("v", "w"), ("y", "i"), ("z", "s"), ("h", "")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _sound(a), _sound(b), autojunk=False).ratio()


def _prob(words: list[dict]) -> float:
    return sum(float(w.get("p") or 0) for w in words) / len(words)


def _replaces(heard: list[dict], new: dict) -> float:
    """Wie gut passt das Listenwort an diese Stelle? 0 = nicht übernehmen."""
    if abs((heard[0]["start"] + heard[-1]["end"]) - (new["start"] + new["end"])) / 2 > 0.6:
        return 0.0
    p_old, p_new = _prob(heard), float(new.get("p") or 0)
    # Kurze Namen (Eli, Sid, Kony) klingen schnell wie Alltagswörter: strenger
    size = len(_norm(new["word"]))
    short = size <= 3
    if p_new < 0.5 or p_new < p_old or p_old > (0.6 if short else 0.75 if size <= 6 else 0.9):
        return 0.0
    need = 0.9 if short else 0.8 if size <= 6 or len(heard) > 1 else 0.7
    score = similar("".join(w["word"] for w in heard), new["word"])
    return score if score >= need else 0.0


def fuse(base: list[dict], boosted: list[dict], words: list[str]) -> list[dict]:
    """Listenwörter aus dem zweiten Durchlauf in den Text des ersten einsetzen (Regeln siehe Modulkopf)."""
    known = {_norm(w): w for w in words}
    old = [w for seg in base for w in seg.get("words") or []]
    new = [w for seg in boosted for w in seg.get("words") or []]
    swaps: dict[int, tuple[int, str, float]] = {}  # erstes altes Wort → (Anzahl, neues Wort, alte Sicherheit – bleibt im Editor als unsicher markiert)
    ops = SequenceMatcher(None, [_norm(w["word"]) for w in old], [_norm(w["word"]) for w in new], autojunk=False)
    for tag, i1, i2, j1, j2 in ops.get_opcodes():
        if tag != "replace":
            continue
        pos = i1
        for w in new[j1:j2]:
            if _norm(w["word"]) not in known:
                continue
            spans = [(_replaces(old[i:i + n], w), -n, i) for n in (1, 2, 3) for i in range(pos, i2 - n + 1)]
            score, n, i = max(spans, default=(0.0, 0, 0))
            if score:
                swaps[i] = (-n, known[_norm(w["word"])], _prob(old[i:i - n]))
                pos = i - n
    if not swaps:
        return base
    out, i = [], 0
    skip = 0
    for seg in base:
        ws = []
        for w in seg.get("words") or []:
            if i in swaps:
                n, text, p = swaps[i]
                last = old[i + n - 1]
                tail = re.search(r"[^\w]*$", last["word"])
                log.info("Wortliste: „%s“ statt „%s“", text, "".join(x["word"] for x in old[i:i + n]).strip())
                ws.append({**w, "end": last["end"], "word": f" {text}{tail.group() if tail else ''}", "p": p})
                skip = n
            if skip:
                skip -= 1
            else:
                ws.append(w)
            i += 1
        if ws or not seg.get("words"):
            out.append({**seg, "words": ws, "text": "".join(w["word"] for w in ws).strip() or seg.get("text", "")})
    return out


def _in_transcripts(word: str) -> bool:
    """Steht das Wort schon in einem automatischen Transkript, kennt Whisper es und braucht keine Hilfe."""
    pat = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
    for f in get_settings().projects_dir.glob("*/transcript.json"):
        try:
            if any(pat.search(seg.get("text", "")) for seg in json.loads(f.read_text(encoding="utf-8"))["segments"]):
                return True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return False


def learn(channel: str, before: list[dict], after: list[dict]) -> list[str]:
    """Aus einer Korrektur im Editor lernen: verhörtes Wort → richtiges Wort, gemerkt für diesen Kanal."""
    key = _channel(channel)
    if not key:
        return []
    old = [_norm(w["word"]) for seg in before for w in seg.get("words") or []]
    fixed = [w["word"].strip(" .,!?…:;\"„“") for seg in after for w in seg.get("words") or []]
    fixed = [w for w in fixed if w]
    found = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, old, [_norm(w) for w in fixed], autojunk=False).get_opcodes():
        if tag != "replace":
            continue
        for w in fixed[j1:j2]:
            if (len(_norm(w)) >= 4 and " " not in w and _norm(w) not in old
                    and max(similar(o, w) for o in old[i1:i2]) >= 0.4 and not _in_transcripts(w)):
                found.append(w)
    known = {_norm(w) for w in (*CHANNELS.get(key, ()), *SLANG)}
    found = [w for w in dict.fromkeys(found) if _norm(w) not in known]
    if found:
        data = _learned()
        data[key] = [*(w for w in data.get(key, []) if w not in found), *found][-MAX_LEARNED:]
        f = _learned_file()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    return found
