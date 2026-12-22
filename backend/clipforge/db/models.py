"""Datenmodell: Projekt (Quelle) → Clips → Exporte; Jobs für Hintergrundarbeit."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC)


class Project(SQLModel, table=True):
    id: str = Field(default_factory=_id, primary_key=True)
    url: str
    platform: str  # youtube | twitch | local
    kind: str  # video | vod | live | clip | file
    source_id: str = ""
    title: str = ""
    channel: str = ""
    duration: float = 0.0
    thumbnail: str = ""
    width: int = 0
    height: int = 0
    fps: float = 0.0
    # ingesting | ready | analyzing | analyzed | error
    status: str = "ingesting"
    error: dict | None = Field(default=None, sa_column=Column(JSON))
    meta: dict = Field(default_factory=dict, sa_column=Column(JSON))  # kapitel, heatmap etc.
    has_proxy: bool = False
    has_transcript: bool = False
    has_analysis: bool = False
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Clip(SQLModel, table=True):
    id: str = Field(default_factory=_id, primary_key=True)
    project_id: str = Field(index=True, foreign_key="project.id")
    title: str = "Clip"
    start: float
    end: float
    origin: str = "manual"  # manual | auto
    score: float = 0.0
    reasons: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    # Viralitäts-Score 0–100 mit Komponenten, Stärken und Schwächen (analysis/virality.py)
    virality: float = Field(default=0.0, index=True)
    virality_info: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    # Upload-Texte: {title, description, hashtags[], source}
    post: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    waiting: bool = Field(default=False, index=True)  # von „Neueste Clips“ geholt, wartet auf Freigabe zum Erstellen
    # Exporteinstellungen, die zuletzt benutzt wurden
    settings: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Export(SQLModel, table=True):
    id: str = Field(default_factory=_id, primary_key=True)
    clip_id: str = Field(index=True)
    project_id: str = Field(index=True)
    job_id: str = ""
    title: str = ""
    status: str = "queued"  # queued | running | done | error | cancelled
    path: str = ""
    thumb_path: str = ""
    srt_path: str = ""
    aspect: str = "9:16"
    virality: float = 0.0
    virality_info: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    # Veröffentlichungen für Score-Feedback: [{platform, url, views, likes, comments, fetched_at, error}]
    published: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    width: int = 0
    height: int = 0
    duration: float = 0.0
    size_bytes: int = 0
    settings: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    error: dict | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)


class Job(SQLModel, table=True):
    id: str = Field(default_factory=_id, primary_key=True)
    kind: str  # ingest | analyze | render | live_clip
    project_id: str = ""
    ref_id: str = ""  # z. B. export_id
    status: str = "queued"  # queued | running | done | error | cancelled
    progress: float = 0.0
    stage: str = ""
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    result: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    error: dict | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Watch(SQLModel, table=True):
    """Auto-Watch für einen Twitch-Kanal.

    mode „vod“: nach Stream-Ende das VOD analysieren und die besten Stellen exportieren.
    mode „clips“: laufend die neuesten Zuschauer-Clips des Kanals holen und fertig schneiden.
    """
    id: str = Field(default_factory=_id, primary_key=True)
    channel: str = Field(index=True)  # Twitch-Login, klein geschrieben
    enabled: bool = True
    auto_export: bool = True
    top_n: int = 3
    min_virality: float = 55.0
    export_settings: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    mode: str = "vod"  # vod | clips
    clips_per_day: int = 1  # nur „clips“: höchstens so viele Clips in 24 Stunden
    review: bool = True  # nur „clips“: vor dem Erstellen auf Freigabe warten
    tiktok_account_id: str = ""  # nur „clips“: fertige Clips als Entwurf an dieses Konto senden; leer = nicht senden
    tiktok_handle: str = ""  # TikTok-Name des Streamers ohne @, wird im Beschreibungstext genannt
    # Schon geholte Clips: [{slug, created, picked_at, project_id, echoes, state: checking|chosen|weak|failed|known}]
    seen_clips: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = "idle"  # idle | live | waiting_vod | processing | error
    is_live: bool = False
    live_title: str = ""
    live_started_at: datetime | None = None
    last_checked_at: datetime | None = None
    last_vod_id: str = ""
    last_project_id: str = ""
    error: str = ""
    created_at: datetime = Field(default_factory=_now)


class TikTokAccount(SQLModel, table=True):
    """Verbundenes TikTok-Konto: öffentliches Profil (public) oder offizielle Anmeldung (api)."""
    id: str = Field(default_factory=_id, primary_key=True)
    source: str = "public"
    username: str = Field(default="", index=True)
    display_name: str = ""
    avatar_url: str = ""
    open_id: str = Field(default="", index=True)
    access_token: str = ""
    refresh_token: str = ""
    scopes: str = ""  # kommagetrennt, wie bei der Anmeldung erlaubt
    token_expires_at: datetime | None = None
    error: str = ""
    synced_at: datetime | None = None
    created_at: datetime = Field(default_factory=_now)


class TikTokVideo(SQLModel, table=True):
    """Aktueller Stand eines hochgeladenen TikTok-Videos."""
    id: str = Field(primary_key=True)  # TikTok-Video-ID
    account_id: str = Field(index=True)
    title: str = ""
    url: str = ""
    cover_url: str = ""
    duration: float = 0.0
    posted_at: datetime | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None  # nur über das öffentliche Profil
    listed: bool = True  # False: beim letzten vollständigen Abruf nicht mehr im Profil
    first_seen_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class TikTokSnapshot(SQLModel, table=True):
    """Zwischenstand der Zahlen eines Videos; daraus entsteht der Verlauf."""
    id: int | None = Field(default=None, primary_key=True)
    video_id: str = Field(index=True)
    at: datetime = Field(index=True)
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None


class TikTokDraft(SQLModel, table=True):
    """Fertiger Clip auf dem Weg ins TikTok-Postfach; gepostet wird er vom Nutzer in der TikTok-App."""
    id: str = Field(default_factory=_id, primary_key=True)
    export_id: str = Field(index=True)
    project_id: str = ""
    account_id: str = Field(index=True)
    title: str = ""
    channel: str = ""
    clip_created_at: datetime = Field(default_factory=_now)
    # waiting | processing | inbox | posted | error | expired | discarded
    status: str = Field(default="waiting", index=True)
    publish_id: str = ""
    attempts: int = 0
    error: str = ""
    created_at: datetime = Field(default_factory=_now)
    sent_at: datetime | None = None
