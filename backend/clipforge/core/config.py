"""Zentrale Konfiguration. Werte kommen aus Umgebungsvariablen (Präfix CLIPFORGE_) oder settings.json."""
from __future__ import annotations

import json
from pathlib import Path
from typing import ClassVar, Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

WhisperModel = Literal["auto", "tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLIPFORGE_", extra="ignore")

    data_dir: Path = Field(default_factory=lambda: Path.home() / "ClipForge")
    host: str = "127.0.0.1"
    port: int = 8765

    # Binaries – leer = über PATH suchen
    ffmpeg_path: str = ""
    ffprobe_path: str = ""
    twitch_downloader_path: str = ""

    # Download
    proxy_height: int = 480
    export_max_height: int = 2160  # Quelle in bestmöglicher Qualität (bis 4K) für den Export
    cookies_file: str = ""
    cookies_from_browser: str = ""  # z. B. "firefox", "chrome", "edge"

    # Transkription
    whisper_model: WhisperModel = "auto"
    whisper_language: str = ""  # leer = automatisch
    whisper_device: Literal["auto", "cpu", "cuda", "vulkan"] = "auto"  # vulkan = whisper.cpp in ffmpeg

    # Render
    encoder: Literal["auto", "libx264", "h264_nvenc", "h264_qsv", "h264_amf"] = "auto"
    # Auto-Watch: Prüfintervall der Twitch-Kanäle in Sekunden; Score-Feedback: Aufrufe alle n Stunden abrufen
    watch_interval: int = 120
    stats_interval_hours: int = 6
    # Upload-Texte: auto = Claude, wenn ANTHROPIC_API_KEY/ant-Login vorhanden, sonst lokal
    ai_metadata: Literal["auto", "claude", "local"] = "auto"
    anthropic_api_key: str = ""
    # Highlights nach Inhalt mit Claude auswählen (kostet pro Analyse) – deshalb standardmäßig aus
    ai_highlights: Literal["off", "claude"] = "off"
    audio_events: bool = True  # Lachen, Schreie und Jubel im Ton erkennen (lokal, kostenlos)
    # TikTok-Auswertung: eigene TikTok-App für die offizielle Anmeldung (ohne geht das öffentliche Profil)
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    # Beschreibungstext aufs Handy (ntfy); leeres Thema = aus
    phone_topic: str = ""
    phone_server: str = "https://ntfy.sh"
    # Adressen (kommagetrennt), die ClipForge einbetten und seine Dashboard-Endpunkte abrufen dürfen: LifeOS-Dashboard
    dashboard_origins: str = "http://127.0.0.1:8000,http://localhost:8000"
    # auto: Grafikkarte (NVENC/QSV/AMF) nutzen, wenn vorhanden – auch im Preset „Maximal“
    prefer_gpu: bool = True
    max_parallel_renders: int = 1
    max_parallel_downloads: int = 2
    quality: Literal["max", "high", "fast"] = "max"  # Standard-Qualitätspreset für Exporte
    # Speicher: automatisch aufräumen (Zwischendateien, alte Quellvideos); fertige Exporte bleiben immer
    cleanup_auto: bool = True
    keep_sources_days: int = Field(default=14, ge=0)  # 0 = Quellvideos nie automatisch löschen
    temp_max_age_hours: int = Field(default=24, ge=1)
    storage_limit_gb: float = Field(default=0, ge=0)  # 0 = kein Limit

    @property
    def db_path(self) -> Path:
        return self.data_dir / "clipforge.db"

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.projects_dir, self.exports_dir, self.models_dir):
            d.mkdir(parents=True, exist_ok=True)

    # Vom Nutzer in der UI änderbare Felder
    EDITABLE: ClassVar[tuple[str, ...]] = (
        "proxy_height", "export_max_height", "cookies_file", "cookies_from_browser", "whisper_model",
        "whisper_language", "whisper_device", "encoder", "prefer_gpu", "ai_metadata", "anthropic_api_key", "ai_highlights", "audio_events", "watch_interval", "stats_interval_hours", "quality", "cleanup_auto", "keep_sources_days", "temp_max_age_hours", "storage_limit_gb", "ffmpeg_path", "ffprobe_path", "twitch_downloader_path",
        "tiktok_client_key", "tiktok_client_secret", "dashboard_origins", "phone_topic", "phone_server",
    )

    def editable_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.EDITABLE}

    def apply(self, values: dict) -> None:
        merged = {**self.editable_dict(), **{k: v for k, v in values.items() if k in self.EDITABLE}}
        validated = Settings.model_validate({**self.model_dump(), **merged})  # wirft bei ungültigen Werten
        for k in self.EDITABLE:
            setattr(self, k, getattr(validated, k))
        self.settings_file.write_text(json.dumps(self.editable_dict(), indent=2), encoding="utf-8")

    def load_overrides(self) -> None:
        if self.settings_file.exists():
            try:
                data = json.loads(self.settings_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return
            for k, v in data.items():
                if k in self.EDITABLE:
                    setattr(self, k, v)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_dirs()
        _settings.load_overrides()
    return _settings


def reset_settings(s: Settings | None = None) -> None:
    """Für Tests."""
    global _settings
    _settings = s
    if s:
        s.ensure_dirs()
