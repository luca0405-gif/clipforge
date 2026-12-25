"""Titel, Beschreibung und Hashtags pro Clip – lokal aus Transkript/Metadaten oder mit Claude (falls eingerichtet)."""
from __future__ import annotations

import json
import logging
import os
import re
from collections import Counter

from pydantic import BaseModel, Field

from ..core.config import get_settings

log = logging.getLogger("clipforge.metadata")

CLAUDE_MODEL = "claude-opus-5-5"
_WORD = re.compile(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß0-9]{3,}")
STOP = set("""aber alle allem allen aller alles also auch auf aus bei beim bin bis bist dann darf darum dass dein deine
dem den denn der des die dies diese diesem diesen dieser doch dort durch eine einem einen einer eines etwas euch euer
für gegen gibt habe haben hast hatte hier hinter ihm ihn ihr ihre ihrem ihren immer jetzt kann kannst kein keine
mal man mehr mein meine mich mir mit muss nach nicht nichts noch nur oder ohne schon sehr sein seine sich sie sind
soll über uns unser unter vom von vor war waren warum was weil welche wenn wer wie wieder will wir wird wirklich
wo zum zur zwar okay also halt eben einfach genau gerade glaube irgendwie leute nochmal ganz gleich dass ja nein
this that with have what your just like they there would about from were will been when into them then than
some because really yeah gonna wanna know think right well going""".split())
BASE_TAGS = {"youtube": ["shorts"], "twitch": ["twitch", "twitchclips"], "local": []}


class Post(BaseModel):
    title: str = Field(description="Packender Titel, max. 70 Zeichen, ohne Hashtags")
    description: str = Field(description="1–3 kurze Sätze, macht neugierig, ohne Hashtags")
    hashtags: list[str] = Field(description="5–8 Hashtags ohne #-Zeichen, relevant und auffindbar")


def _clip_text(segments: list[dict] | None, start: float, end: float) -> str:
    if not segments:
        return ""
    return " ".join(s["text"].strip() for s in segments if s["end"] >= start and s["start"] <= end).strip()


def _tag(s: str) -> str:
    return re.sub(r"[^0-9A-Za-zÄÖÜäöüß]", "", s.replace("&", "und"))


def _clean_tags(tags: list[str], limit: int = 8) -> list[str]:
    out: list[str] = []
    for t in tags:
        t = _tag(t.lstrip("#"))
        if 2 <= len(t) <= 30 and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:limit]


def clip_title(project: dict) -> str:
    """Titel des Twitch-Clips, sofern brauchbar: ohne Emojis, !Befehle und Anhängsel, mindestens zwei echte Wörter."""
    raw = re.split(r"\s[|•]\s|\s[-–]\s*!", project.get("title") or "")[0]
    raw = re.sub(r"(?<!\S)!\w+", "", raw)
    title = re.sub(r"\s+", " ", re.sub(r"[^\w\s.,!?&:%€$'’„“\"#+/()-]", "", raw)).strip(" -–:,")
    if len(re.findall(r"[^\W\d_]{3,}", title)) < 2:
        return f"Neuer Clip von {project['channel']}" if project.get("channel") else ""
    return title if len(title) <= 70 else title[:67].rsplit(" ", 1)[0] + " …"


def local_post(project: dict, clip: dict, segments: list[dict] | None) -> dict:
    """Heuristik ohne Netz: Titel aus der stärksten Aussage, Schlagwörter aus Transkript, Tags, Kanal."""
    meta = project.get("meta") or {}
    if project.get("kind") == "clip" and (known := clip_title(project)):
        # Fertige Twitch-Clips: Einzelne Sätze und Wörter aus 30 s Gespräch ergeben ohne Zusammenhang keinen Titel
        # und keine Hashtags, der Zuschauer hat dem Clip schon einen Namen gegeben
        return {"title": known, "description": f"Clip aus dem Stream von {project.get('channel', '')}.",
                "hashtags": _clean_tags([project.get("channel", ""), *meta.get("categories", [])[:1], "twitch",
                                         "twitchclips", "streamer", "clips"]), "source": "lokal"}
    text = _clip_text(segments, clip["start"], clip["end"])
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 8]
    # Ausrufe/Fragen ziehen in Shorts am stärksten → bevorzugen, sonst die längste Aussage
    hook = next((s for s in sentences if s.endswith(("!", "?"))), max(sentences, key=len) if sentences else "")
    title = (hook or clip.get("title") or project.get("title") or "Highlight").strip()
    if len(title) > 70:
        title = title[:67].rsplit(" ", 1)[0] + " …"
    desc_parts = sentences[:2] if sentences else []
    if project.get("channel"):
        desc_parts.append(f"Clip aus dem Stream von {project['channel']}." if project.get("platform") == "twitch"
                          else f"Ausschnitt aus „{project.get('title', '')}“ von {project['channel']}.")
    words = [w.lower() for w in _WORD.findall(text)]
    freq = Counter(w for w in words if w not in STOP)
    keywords = [w.capitalize() for w, n in freq.most_common(6) if n >= 2][:3]
    tags = [project.get("channel", ""), *meta.get("categories", [])[:1], *keywords, *meta.get("tags", [])[:3],
            *BASE_TAGS.get(project.get("platform", ""), []), "highlights", "clips", "viral"]
    return {"title": title, "description": " ".join(desc_parts).strip(), "hashtags": _clean_tags(tags),
            "source": "lokal"}


def has_claude_access() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return bool(get_settings().anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY")
                or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def claude_available() -> bool:
    s = get_settings()
    if s.ai_metadata == "local":
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return s.ai_metadata == "claude" or has_claude_access()


def claude_post(project: dict, clip: dict, segments: list[dict] | None, virality: dict | None) -> dict:
    import anthropic

    s = get_settings()
    client = anthropic.Anthropic(api_key=s.anthropic_api_key or None, max_retries=2, timeout=90)
    text = _clip_text(segments, clip["start"], clip["end"]) or "(kein Transkript)"
    meta = project.get("meta") or {}
    prompt = (
        "Schreibe Upload-Texte für einen Kurzvideo-Clip (YouTube Shorts, TikTok, Instagram Reels).\n"
        "Ziel: maximale Klickrate und Watchtime, aber ehrlich – nichts versprechen, was nicht im Clip passiert.\n"
        "Sprache: dieselbe wie das Transkript. Titel ≤ 70 Zeichen, gerne mit Spannungsbogen oder Zitat; "
        "Beschreibung 1–3 kurze Sätze; 5–8 Hashtags (Mischung aus Nische, Kanal/Spiel und breit), ohne #.\n\n"
        f"Quelle: {project.get('platform')} · Kanal: {project.get('channel')} · Video: {project.get('title')}\n"
        f"Kategorie/Tags: {', '.join(meta.get('categories', []) + meta.get('tags', [])[:8]) or '–'}\n"
        f"Stärken laut Analyse: {', '.join((virality or {}).get('strengths', [])) or '–'}\n"
        f"Clip-Länge: {clip['end'] - clip['start']:.0f} s\n\nTranskript des Clips:\n{text[:6000]}"
    )
    resp = client.beta.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": {
            "type": "object", "additionalProperties": False, "required": ["title", "description", "hashtags"],
            "properties": {"title": {"type": "string"}, "description": {"type": "string"},
                           "hashtags": {"type": "array", "items": {"type": "string"}}}}}},
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude hat die Anfrage abgelehnt.")
    raw = next(b.text for b in resp.content if b.type == "text")
    post = Post.model_validate(json.loads(raw))
    return {"title": post.title[:100], "description": post.description, "hashtags": _clean_tags(post.hashtags),
            "source": "claude"}


def generate_post(project: dict, clip: dict, segments: list[dict] | None, virality: dict | None = None,
                  allow_ai: bool = True) -> dict:
    """Claude, wenn eingerichtet; bei Fehlern oder ohne Zugang die lokale Heuristik (mit Hinweis)."""
    if allow_ai and claude_available():
        try:
            return claude_post(project, clip, segments, virality)
        except Exception as e:  # Netz, Auth, Limit: Clip bekommt trotzdem Texte
            log.warning("Claude-Metadaten fehlgeschlagen: %s", e)
            res = local_post(project, clip, segments)
            res["note"] = f"Claude nicht erreichbar ({type(e).__name__}), lokal erzeugt."
            return res
    return local_post(project, clip, segments)
