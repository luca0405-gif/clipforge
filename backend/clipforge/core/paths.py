from __future__ import annotations

from pathlib import Path

from .config import get_settings


def project_dir(project_id: str) -> Path:
    d = get_settings().projects_dir / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_dir(export_id: str) -> Path:
    d = get_settings().exports_dir / export_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def fonts_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "assets" / "fonts"
