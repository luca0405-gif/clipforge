from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    url: str
    auto_analyze: bool = True
    analyze_options: dict[str, Any] = Field(default_factory=dict)


class AnalyzeOptions(BaseModel):
    transcribe: bool = True
    scenes: bool = True
    chat: bool = True
    force: bool = False
    target_len: float = Field(30, ge=5, le=180)
    min_len: float = Field(12, ge=3, le=120)
    max_len: float = Field(75, ge=10, le=600)
    count: int = Field(10, ge=1, le=50)
    weights: dict[str, float] | None = None


class ClipCreate(BaseModel):
    title: str = "Clip"
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    settings: dict[str, Any] = Field(default_factory=dict)


class ClipUpdate(BaseModel):
    title: str | None = None
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, gt=0)
    settings: dict[str, Any] | None = None


class Rect(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


class ExportRequest(BaseModel):
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "9:16"
    layout: Literal["fit", "blur", "crop", "track", "split"] = "crop"
    captions: Literal["none", "glass", "karaoke", "bold", "clean"] = "glass"
    glass_mode: Literal["dark", "light"] = "dark"
    quality: Literal["max", "high", "fast"] | None = None
    normalize: bool = True
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)
    content: Rect | None = None
    facecam: Rect | None = None
    facecam_ratio: float = Field(0.4, ge=0.2, le=0.6)
    facecam_top: bool = True


class LiveStart(BaseModel):
    url: str
    buffer_minutes: int = Field(10, ge=1, le=120)


class LiveClip(BaseModel):
    seconds: float = Field(60, ge=5, le=3600)
    title: str = ""
