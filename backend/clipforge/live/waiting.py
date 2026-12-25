"""Neue Twitch-Clips, die auf Freigabe warten: erst Einstellungen ansehen oder ändern, dann erstellen lassen."""
from __future__ import annotations

from sqlmodel import Session, col, select

from ..api.schemas import ExportRequest
from ..db.models import Clip, Export, Project, Watch

# Hängen vom Bild des einzelnen Clips ab und werden deshalb nicht auf andere übertragen
PER_CLIP = {"focus_x", "focus_y", "content", "facecam", "range", "headline"}


def usable(settings: dict) -> dict:
    """Vollständige Einstellungen; ohne markierten Facecam-Bereich folgt der Ausschnitt dem Gesicht."""
    req = ExportRequest.model_validate({k: v for k, v in settings.items() if k != "range"})
    if req.layout == "split" and not req.facecam:
        req = req.model_copy(update={"layout": "track"})
    return req.model_dump(mode="json")


def hold(s: Session, c: Clip, settings: dict | None = None) -> None:
    """Clip warten lassen, vorbelegt mit den Einstellungen des Kanals."""
    if settings is None:
        p = s.get(Project, c.project_id)
        w = s.get(Watch, p.meta.get("watch_id", "")) if p else None
        settings = c.settings or (w.export_settings if w else {})
    c.settings, c.waiting = usable(settings), True
    s.add(c)


def rows(s: Session, removed: bool = False) -> list[tuple[Clip, Project]]:
    """Wartende Clips, auf Twitch zuletzt erstellte zuerst. removed: stattdessen die aussortierten, nie erstellten."""
    found = s.exec(select(Clip, Project).join(Project, col(Project.id) == col(Clip.project_id))
                   .where(col(Clip.waiting).is_(not removed))).all()
    if removed:
        made = set(s.exec(select(Export.clip_id)).all())
        found = [(c, p) for c, p in found if c.settings and p.meta.get("watch_id") and c.id not in made]
    return sorted(found, key=lambda x: x[1].meta.get("clip_created_at") or x[0].created_at.isoformat(), reverse=True)


def sorted_out(s: Session) -> dict[str, str]:
    """Projekte, deren automatisch geholter Clip aussortiert ist → ID dieses Clips zum Zurückholen.

    Nicht dabei: von Hand angelegte, noch laufende oder wartende, mit Video und solche mit selbst angelegten oder
    geschnittenen Clips."""
    keep = set(s.exec(select(Export.project_id)).all())
    clips: dict[str, list[Clip]] = {}
    for c in s.exec(select(Clip)).all():
        clips.setdefault(c.project_id, []).append(c)
    out = {}
    for p in s.exec(select(Project).where(Project.status == "analyzed")).all():
        own = clips.get(p.id, [])
        if p.id in keep or not own or not p.meta.get("watch_id") or p.meta.get("kept"):
            continue
        decided = "choice" in p.meta or any(c.settings for c in own)
        if decided and not any(c.waiting or c.origin != "auto" for c in own):
            out[p.id] = own[0].id
    return out


def title(c: Clip) -> str:
    return (c.post or {}).get("title") or c.title


def listing(s: Session, removed: bool = False) -> list[dict]:
    return [{"id": c.id, "project_id": p.id, "title": title(c), "channel": p.channel, "duration": c.end - c.start,
             "clip_created_at": p.meta.get("clip_created_at"), "settings": c.settings,
             "reasons": (p.meta.get("choice") or {}).get("reasons") or [],
             "thumb_url": p.thumbnail or (f"/api/projects/{p.id}/thumb" if p.has_proxy else ""),
             "path": f"/p/{p.id}?tab=export"} for c, p in rows(s, removed)]


def apply(s: Session, settings: dict, future: bool) -> int:
    """Einstellungen auf alle wartenden Clips übertragen, mit future auch als Vorgabe für künftige."""
    shared = {k: v for k, v in usable(settings).items() if k not in PER_CLIP}
    found = rows(s)
    for c, _ in found:
        c.settings = usable({**c.settings, **shared})
        s.add(c)
    if future:
        for w in s.exec(select(Watch).where(Watch.mode == "clips")).all():
            w.export_settings = usable(shared)
            s.add(w)
    s.commit()
    return len(found)
