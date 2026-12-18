"""Typisierte Fehler mit stabilen Codes, verständlicher Meldung und Lösungshinweis."""
from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    BINARY_MISSING = "BINARY_MISSING"
    JS_RUNTIME_MISSING = "JS_RUNTIME_MISSING"
    INVALID_URL = "INVALID_URL"
    UNSUPPORTED_SITE = "UNSUPPORTED_SITE"
    DRM_PROTECTED = "DRM_PROTECTED"
    GEO_BLOCKED = "GEO_BLOCKED"
    LOGIN_REQUIRED = "LOGIN_REQUIRED"
    AGE_RESTRICTED = "AGE_RESTRICTED"
    SUBSCRIBER_ONLY = "SUBSCRIBER_ONLY"
    PRIVATE_VIDEO = "PRIVATE_VIDEO"
    VIDEO_UNAVAILABLE = "VIDEO_UNAVAILABLE"
    LIVE_NOT_STARTED = "LIVE_NOT_STARTED"
    NOT_LIVE = "NOT_LIVE"
    VOD_EXPIRED = "VOD_EXPIRED"
    RATE_LIMITED = "RATE_LIMITED"
    NETWORK_ERROR = "NETWORK_ERROR"
    CERTIFICATE_ERROR = "CERTIFICATE_ERROR"
    DOWNLOAD_FAILED = "DOWNLOAD_FAILED"
    DISK_FULL = "DISK_FULL"
    RENDER_FAILED = "RENDER_FAILED"
    RENDER_STALLED = "RENDER_STALLED"
    TRANSCRIBE_FAILED = "TRANSCRIBE_FAILED"
    INVALID_RANGE = "INVALID_RANGE"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    CANCELLED = "CANCELLED"
    INTERNAL = "INTERNAL"


_STATUS = {
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.INVALID_URL: 422,
    ErrorCode.UNSUPPORTED_SITE: 422,
    ErrorCode.INVALID_RANGE: 422,
    ErrorCode.BINARY_MISSING: 503,
    ErrorCode.JS_RUNTIME_MISSING: 503,
    ErrorCode.INTERNAL: 500,
}


class ClipError(Exception):
    def __init__(self, code: ErrorCode, message: str, hint: str = "", detail: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.detail = detail

    @property
    def status(self) -> int:
        return _STATUS.get(self.code, 400)

    def to_dict(self) -> dict:
        return {"code": self.code.value, "message": self.message, "hint": self.hint, "detail": self.detail[-4000:]}
