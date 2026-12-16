"""Szenenschnitte mit PySceneDetect (Breakthrough/PySceneDetect, BSD-3)."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path


def detect_scenes(src: Path, duration: float, *, on_progress: Callable[[float], None] | None = None,
                  check_cancel: Callable[[], None] | None = None) -> list[float]:
    """Liefert Zeitpunkte (Sekunden) von Szenenwechseln."""
    from scenedetect import AdaptiveDetector, SceneManager, open_video

    video = open_video(str(src))
    sm = SceneManager()
    sm.auto_downscale = True
    sm.add_detector(AdaptiveDetector(min_scene_len=15))
    # Lange Videos: nur jedes 2. Frame prüfen, schneller bei kaum Genauigkeitsverlust
    skip = 1 if duration > 1800 else 0
    step = max(30.0, duration / 50)
    t = 0.0
    while t < duration:
        if check_cancel:
            check_cancel()
        t = min(duration, t + step)
        sm.detect_scenes(video=video, end_time=t, frame_skip=skip)
        if on_progress:
            on_progress(t / duration)
        if video.position.seconds < t - 1:  # Videoende erreicht
            break
    scenes = sm.get_scene_list()
    return [round(s[0].seconds, 3) for s in scenes[1:]]
