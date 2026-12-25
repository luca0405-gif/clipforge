"""Gesichtsverfolgung für automatisches Reframing (9:16, 1:1) und Facecam-Erkennung.

Primär YuNet (ShiqiYu/YuNet, MIT) über OpenCV: findet auch kleine, entfernte Gesichter. Fallback MediaPipe Face
Detector (google-ai-edge/mediapipe, Apache-2.0), danach OpenCV-Haar-Kaskade.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ..core.config import get_settings
from ..system.binaries import NO_WINDOW, ffmpeg_path

log = logging.getLogger("clipforge.faces")

MP_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/"
                "float16/latest/blaze_face_short_range.tflite")
SAMPLE_W = 480
YUNET_W = 854  # mehr Bildpunkte für kleine Gesichter (~15 ms pro Bild auf der CPU)
YUNET_MODEL = Path(__file__).parent.parent / "assets" / "yunet" / "face_detection_yunet_2023mar.onnx"


class _Detector:
    def __init__(self) -> None:
        self.kind = "none"
        self._mp = None
        self._cv = None
        self._yunet = None
        self._lock = threading.Lock()  # YuNet merkt sich die Bildgröße; Export und Vorschau laufen parallel
        self.width = SAMPLE_W
        try:
            import cv2

            # Über den Speicher laden: OpenCV öffnet unter Windows keine Pfade mit Umlauten
            self._yunet = cv2.FaceDetectorYN.create("onnx", np.fromfile(YUNET_MODEL, dtype=np.uint8),
                                                    np.zeros(0, dtype=np.uint8), (320, 320), 0.6, 0.3, 50)
            self.kind, self.width = "yunet", YUNET_W
            return
        except Exception as e:  # noqa: BLE001
            log.warning("YuNet nicht nutzbar (%s) – nutze MediaPipe.", e)
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision

            model = get_settings().models_dir / "blaze_face_short_range.tflite"
            if not model.exists():
                urllib.request.urlretrieve(MP_MODEL_URL, model)
            self._mp = vision.FaceDetector.create_from_options(
                vision.FaceDetectorOptions(base_options=BaseOptions(model_asset_path=str(model)),
                                           min_detection_confidence=0.5))
            self._mpmod = mp
            self.kind = "mediapipe"
        except Exception as e:  # noqa: BLE001
            log.info("MediaPipe nicht nutzbar (%s) – nutze OpenCV-Haar.", e)
            import cv2

            self._cv = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
            self.kind = "haar"

    def detect(self, rgb: np.ndarray) -> list[tuple[float, float, float, float, float]]:
        """→ [(x, y, w, h, score)] normiert auf 0..1."""
        h, w = rgb.shape[:2]
        if self._yunet is not None:
            with self._lock:
                self._yunet.setInputSize((w, h))
                _, found = self._yunet.detect(np.ascontiguousarray(rgb[:, :, ::-1]))
            return [(float(f[0]) / w, float(f[1]) / h, float(f[2]) / w, float(f[3]) / h, float(f[14]))
                    for f in (found if found is not None else [])]
        if self._mp is not None:
            img = self._mpmod.Image(image_format=self._mpmod.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            res = self._mp.detect(img)
            out = []
            for d in res.detections:
                b = d.bounding_box
                out.append((b.origin_x / w, b.origin_y / h, b.width / w, b.height / h,
                            d.categories[0].score if d.categories else 0.5))
            return out
        import cv2

        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        faces = self._cv.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24))
        return [(x / w, y / h, fw / w, fh / h, 0.6) for (x, y, fw, fh) in faces]


_detector: _Detector | None = None


def detector() -> _Detector:
    global _detector
    if _detector is None:
        _detector = _Detector()
    return _detector


def _frames(src: Path, start: float, end: float, fps: float, src_w: int, src_h: int, width: int = SAMPLE_W):
    h = int(round(width * src_h / max(src_w, 1) / 2) * 2) or 270
    proc = subprocess.Popen(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", str(src),
         "-t", f"{end - start:.3f}", "-vf", f"fps={fps},scale={width}:{h}", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    size = width * h * 3
    i = 0
    assert proc.stdout
    while True:
        buf = proc.stdout.read(size)
        if len(buf) < size:
            break
        yield start + i / fps, np.frombuffer(buf, dtype=np.uint8).reshape(h, width, 3)
        i += 1
    proc.wait()


def track_faces(src: Path, start: float, end: float, src_w: int, src_h: int, *, fps: float = 4.0,
                on_progress: Callable[[float], None] | None = None,
                check_cancel: Callable[[], None] | None = None) -> dict:
    """Verfolgt das Hauptgesicht. Rückgabe: Keyframes [{t, cx, cy, size}] relativ zum Clipstart + Median-Box."""
    det = detector()
    raw: list[tuple[float, tuple | None]] = []
    prev = None
    total = max(1, int((end - start) * fps))
    for k, (t, frame) in enumerate(_frames(src, start, end, fps, src_w, src_h, det.width)):
        if check_cancel:
            check_cancel()
        faces = det.detect(frame)
        pick = None
        if faces:
            def rank(f, prev=prev):  # groß + nah am vorherigen Gesicht
                cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
                cont = 0 if prev is None else abs(cx - prev[0]) + abs(cy - prev[1])
                return f[2] * f[3] * f[4] - 0.3 * cont
            f = max(faces, key=rank)
            pick = (f[0] + f[2] / 2, f[1] + f[3] / 2, f[2], f[3], f[0], f[1])
            prev = pick
        raw.append((t - start, pick))
        if on_progress:
            on_progress(min(1.0, (k + 1) / total))

    found = [p for _, p in raw if p]
    if not found:
        return {"detector": det.kind, "keyframes": [], "box": None, "coverage": 0.0}
    # Lücken füllen (letzter bekannter Wert), dann ruhige Kameraführung
    last = found[0]
    filled = []
    for _, p in raw:
        last = p or last
        filled.append(last)
    xs, ys = camera_path([p[0] for p in filled], 0.05), camera_path([p[1] for p in filled], 0.08)
    keys = [{"t": round(t, 3), "cx": round(float(x), 4), "cy": round(float(y), 4), "size": round(p[3], 4)}
            for (t, _), x, y, p in zip(raw, xs, ys, filled, strict=True)]
    arr = np.array([(p[4], p[5], p[2], p[3]) for p in found])
    box = np.median(arr, axis=0).tolist()
    return {"detector": det.kind, "keyframes": keys, "coverage": round(len(found) / len(raw), 3),
            "box": {"x": box[0], "y": box[1], "w": box[2], "h": box[3]}}


def camera_path(values: list[float], dead: float) -> np.ndarray:
    """Ruhige Kamera: einzelne Ausreißer weg, stehen bleiben in der Totzone, Bewegungen weich an- und auslaufen lassen.
    Szenenwechsel (Sprünge über 0,2) bleiben harte Schnitte."""
    v = np.asarray(values, dtype=np.float64)
    pad = np.pad(v, 2, mode="edge")
    v = np.median(np.stack([pad[i: i + v.size] for i in range(5)]), axis=0)
    held = v.copy()
    for i in range(1, v.size):
        held[i] = v[i] if abs(v[i] - held[i - 1]) > dead else held[i - 1]
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
    kernel /= kernel.sum()
    parts = np.split(held, np.flatnonzero(np.abs(np.diff(held)) > 0.2) + 1)
    return np.concatenate([np.convolve(np.pad(p, 6, mode="edge"), kernel, mode="valid") for p in parts])


def suggest_facecam(box: dict | None) -> dict | None:
    """Leitet aus der Median-Gesichtsbox ein Facecam-Rechteck ab (für Streams mit fester Webcam-Ecke)."""
    if not box:
        return None
    cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
    w = min(1.0, box["w"] * 3.2)
    h = min(1.0, box["h"] * 3.0)
    x = min(max(0.0, cx - w / 2), 1 - w)
    y = min(max(0.0, cy - h / 2), 1 - h)
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
