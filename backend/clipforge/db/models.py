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
