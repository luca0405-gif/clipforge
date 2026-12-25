from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ..render.captions import DEFAULT_STYLE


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


class PostText(BaseModel):
    title: str = Field("", max_length=150)
    description: str = Field("", max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    source: str = "manuell"


class ClipUpdate(BaseModel):
    title: str | None = None
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, gt=0)
    settings: dict[str, Any] | None = None
    post: PostText | None = None
    waiting: bool | None = None


class Rect(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


class CaptionOpts(BaseModel):
    """Anpassungen eines Untertitel-Presets; None = Wert des Presets."""
    font: str | None = None
    color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    highlight: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    outline_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    box_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    glow_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")
    size: float | None = Field(None, ge=0.5, le=1.8)
    outline: float | None = Field(None, ge=0, le=2.5)
    position: float | None = Field(None, ge=0.1, le=0.96)  # 0 = oben, 1 = unten
    uppercase: bool | None = None
    max_words: int | None = Field(None, ge=1, le=10)


class CaptionPreview(BaseModel):
    captions: str = Field(DEFAULT_STYLE, pattern=r"^[a-z]+$")
    caption_opts: CaptionOpts | None = None
    word_anim: str = "auto"
    glass_mode: Literal["dark", "light"] = "dark"
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "9:16"
    clip_id: str | None = None
    layout: Literal["fit", "blur", "crop", "track", "split"] = "crop"
    headline: str = Field("", max_length=40)


class ExportRequest(BaseModel):
    aspect: Literal["16:9", "9:16", "1:1", "4:5"] = "9:16"
    layout: Literal["fit", "blur", "crop", "track", "split"] = "blur"  # ganzes Bild, Hintergrund unscharf
    captions: str = Field(DEFAULT_STYLE, pattern=r"^[a-z]+$")  # Preset-ID aus /caption-styles oder "none"
    caption_opts: CaptionOpts | None = None
    glass_mode: Literal["dark", "light"] = "dark"
    # Animation; auto = Standard des Presets (siehe captions.ANIMATIONS)
    word_anim: Literal["auto", "reveal", "pop", "bounce", "highlight", "fade", "typewriter", "slide", "group"] = "auto"
    quality: Literal["max", "high", "fast"] | None = None
    normalize: bool = True
    volume: float = Field(1.0, ge=0, le=2)  # nach der Normalisierung; 1 = unverändert
    # "1080": 1080×1920 (TikTok/Reels/Shorts), "2160": 2160×3840 für YouTube Shorts (besserer VP9/AV1-Encode)
    resolution: Literal["1080", "2160"] = "1080"
    sharpen: bool = True
    # auto = Einstellungen (Standard: GPU, falls vorhanden), gpu = NVENC/QSV/AMF erzwingen, cpu = x264
    encoder_mode: Literal["auto", "gpu", "cpu"] = "auto"
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)
    content: Rect | None = None
    facecam: Rect | None = None
    facecam_ratio: float = Field(0.4, ge=0.2, le=0.6)
    facecam_top: bool = True
    headline: str = Field("", max_length=40)  # 2–3 Wörter über dem Bild, leer = keine


class LiveStart(BaseModel):
    url: str
    buffer_minutes: int = Field(10, ge=1, le=120)


class LiveClip(BaseModel):
    seconds: float = Field(60, ge=5, le=3600)
    title: str = ""


class WatchCreate(BaseModel):
    channel: str = Field(min_length=3, max_length=200)
    auto_export: bool = True
    top_n: int = Field(3, ge=1, le=20)
    min_virality: float = Field(55, ge=0, le=100)
    export_settings: dict[str, Any] = Field(default_factory=dict)
    mode: Literal["vod", "clips"] = "vod"
    clips_per_day: int = Field(1, ge=1, le=10)
    review: bool = True
    tiktok_account_id: str = ""
    tiktok_handle: str | None = Field(None, max_length=200)  # None = bekannten Namen eintragen


class WatchUpdate(BaseModel):
    enabled: bool | None = None
    auto_export: bool | None = None
    top_n: int | None = Field(None, ge=1, le=20)
    min_virality: float | None = Field(None, ge=0, le=100)
    export_settings: dict[str, Any] | None = None
    mode: Literal["vod", "clips"] | None = None
    clips_per_day: int | None = Field(None, ge=1, le=10)
    review: bool | None = None
    tiktok_account_id: str | None = None
    tiktok_handle: str | None = Field(None, max_length=200)


class WaitingSettings(BaseModel):
    settings: ExportRequest
    future: bool = False  # auch als Vorgabe für künftige Clips merken


class WaitingExport(BaseModel):
    clip_ids: list[str] | None = None  # None = alle


class VolumeChange(BaseModel):
    volume: float = Field(ge=0, le=2)


class PublishedAdd(BaseModel):
    url: str = Field(min_length=8, max_length=500)


class CaptionWord(BaseModel):
    start: float
    end: float
    word: str = Field(max_length=200)
    p: float | None = None


class CaptionSegment(BaseModel):
    start: float = 0.0
    end: float = 0.0
    text: str = ""
    words: list[CaptionWord]


class CaptionText(BaseModel):
    segments: list[CaptionSegment] = Field(max_length=5000)
