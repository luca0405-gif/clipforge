import json
import re
import subprocess

import numpy as np
import pytest

from clipforge.analysis.virality import score_clip
from clipforge.api.schemas import ExportRequest
from clipforge.render import builder


def test_output_fps_keeps_source_rate():
    assert builder.output_fps(59.94) == "60000/1001"
    assert builder.output_fps(29.97) == "30000/1001"
    assert builder.output_fps(60) == "60"
    assert builder.output_fps(144) == "60"
    assert builder.output_fps(25) == "25"


def test_encoder_args_upload_conform():
    a = builder.encoder_args("max", "libx264", 60)
    assert a[a.index("-g") + 1] == "30" and a[a.index("-bf") + 1] == "2"
    assert "+cgop" in a and a[a.index("-b:a") + 1] == "384k" and "+faststart" in a
    assert a[a.index("-color_range") + 1] == "tv"


def test_sizes_and_sharpen():
    assert builder.output_size("9:16", 1920, 1080, uhd=True) == (2160, 3840)
    assert builder.output_size("16:9", 1920, 1080, uhd=True) == (1920, 1080)
    crop = builder.describe({"layout": "crop"})
    f = builder.upscale_factor(crop, 1920, 1080, 1080, 1920)
    assert 1.7 < f < 1.8 and builder.sharpen_filter(f).startswith("cas=")
    assert builder.sharpen_filter(builder.upscale_factor(builder.describe({"layout": "fit"}), 1920, 1080, 1920, 1080)) is None


def test_two_pass_loudnorm_chain():
    m = {"input_i": "-23.1", "input_tp": "-4.2", "input_lra": "6.0", "input_thresh": "-33.5", "target_offset": "0.3"}
    c = builder.audio_chain("[0:a]", "[a]", 10, True, m, soxr=False)
    assert "measured_I=-23.1" in c and "linear=true" in c and c.endswith("aresample=48000[a]")


@pytest.mark.parametrize("volume, expected", [(1.0, -14), (0.5, -20), (1.5, -10.5)])
def test_volume_changes_finished_loudness(volume, expected):
    chain = builder.audio_chain("[0:a]", "[a]", 6, True, None, soxr=False, volume=volume)
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-f", "lavfi", "-i", "sine=f=500:d=6,volume=-6dB", "-filter_complex",
                          f"{chain};[a]ebur128=peak=true[o]", "-map", "[o]", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    summary = err[err.rindex("Summary:"):]
    loud = float(re.search(r"I:\s+(-?[\d.]+)", summary)[1])
    assert abs(loud - expected) < 1.5 and float(re.search(r"Peak:\s+(-?[\d.]+)", summary)[1]) <= -0.5


def test_finished_video_volume_changes_without_touching_picture(client, tmp_path):
    from clipforge.db.models import Export
    from clipforge.db.session import session_scope

    work = tmp_path / "e"
    work.mkdir()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3", "-f", "lavfi", "-i",
                    "sine=f=500:d=3", "-c:v", "libx264", "-c:a", "aac", str(work / "clip.mp4")], check=True)

    def level(eid="x"):
        with session_scope() as s:
            path = s.get(Export, eid).path
        err = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
        md5 = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-map", "0:v", "-c", "copy", "-f", "md5", "-"], capture_output=True, text=True).stdout
        return float(re.search(r"mean_volume: (-?[\d.]+)", err)[1]), md5

    with session_scope() as s:
        s.add(Export(id="x", clip_id="c", project_id="p", status="done", path=str(work / "clip.mp4"), settings={"captions": "none"}))
        s.add(Export(id="stumm", clip_id="c", project_id="p", status="done", path=str(work / "clip.mp4"), settings={"volume": 0}))
        s.commit()
    before, picture = level()
    r = client.put("/api/exports/x/volume", json={"volume": 0.5}).json()
    assert r["settings"] == {"captions": "none", "volume": 0.5, "rendered_volume": 1.0}
    assert abs(level()[0] - (before - 6)) < 0.3 and level()[1] == picture
    client.put("/api/exports/x/volume", json={"volume": 2})  # immer vom Original aus, nicht von 50 %
    assert abs(level()[0] - (before + 6)) < 0.3
    client.put("/api/exports/x/volume", json={"volume": 0})
    assert level()[0] < -80
    client.put("/api/exports/x/volume", json={"volume": 1})
    assert level() == (before, picture) and [f.name for f in work.iterdir()] == ["clip.mp4"]
    assert client.put("/api/exports/stumm/volume", json={"volume": 1}).status_code == 409


def test_volume_is_limited():
    assert "volume=0.000" in builder.audio_chain("[0:a]", "[a]", 5, False, volume=0)
    assert "volume" not in builder.audio_chain("[0:a]", "[a]", 5, True)
    with pytest.raises(ValueError):
        ExportRequest(volume=3)


def test_tonemap_runs(tmp_path):
    src = tmp_path / "hdr.mkv"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=s=320x180:r=30:d=0.5", "-pix_fmt", "yuv420p10le", "-c:v", "libx264",
                    str(src)],  # bewusst ohne HDR-Tags: tonemap_chain setzt den Eingangs-Farbraum selbst
                   check=True)
    out = tmp_path / "sdr.mp4"
    graph = builder.tonemap_chain("[0:v]", "[t]") + ";[t]format=yuv420p[v]"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-filter_complex", graph,
                    "-map", "[v]", *builder.encoder_args("fast", "libx264", 30), str(out)], check=True)
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(out)],
                                     capture_output=True, text=True).stdout)["streams"][0]
    assert info["color_transfer"] == "bt709" and info["pix_fmt"] == "yuv420p"


def _curve(n=300, peak_at=100):
    c = np.full(n, 0.1, dtype=np.float32)
    c[peak_at - 5: peak_at + 5] = 1.0
    return c


def test_virality_prefers_hook_payoff_and_length():
    curve = _curve()
    good = score_clip(82, 108, curve, None, None)  # Höhepunkt bei ~75 %, 26 s
    flat = score_clip(200, 226, curve, None, None)  # nichts passiert
    long = score_clip(40, 160, curve, None, None)  # 120 s, zu lang
    assert good["score"] > long["score"] > flat["score"]
    assert 0 <= flat["score"] < 35 and good["score"] > 55


def test_virality_audience_and_spoken_hook():
    curve = _curve()
    aud = np.zeros(300, dtype=np.float32)
    aud[95:105] = 1.0
    words = [{"start": 82.2, "end": 82.6, "word": "Was?!"}] + [
        {"start": 83 + i * 0.4, "end": 83.3 + i * 0.4, "word": "wort"} for i in range(50)]
    base = score_clip(82, 108, curve, None, None)
    rich = score_clip(82, 108, curve, aud, [{"start": 82, "end": 104, "text": "", "words": words}])
    assert rich["score"] > base["score"] and "audience" in rich["parts"] and "speech" in rich["parts"]


def test_source_size_when_ytdlp_knows_only_height(client, tmp_path, monkeypatch):
    """Twitch-Clip in 2560×1440: yt-dlp nennt nur die Höhe, früher wurde mit 1920×1440 gerechnet."""
    import subprocess

    import clipforge.render.pipeline as pipeline
    from clipforge.db.models import Project

    f = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=2560x1440:d=0.2:r=10", str(f)], check=True)
    p = Project(url="https://clips.twitch.tv/Abc", platform="twitch", kind="clip", height=1440)
    res = {"inputs": [{"url": str(f), "headers": {}, "has_video": True}], "width": None, "height": 1440}
    monkeypatch.setattr(pipeline, "parse_source", lambda u: None)
    monkeypatch.setattr(pipeline, "resolve_streams", lambda *a: dict(res))
    r = pipeline.resolve_inputs(p)
    assert (r["width"], r["height"]) == (2560, 1440)
    res["inputs"][0]["url"] = str(tmp_path / "fehlt.mp4")  # nicht lesbar: 16:9 aus der Höhe
    r = pipeline.resolve_inputs(p)
    assert (r["width"], r["height"]) == (2560, 1440)


def test_ellipses_are_dropped():
    from clipforge.render.pipeline import drop_ellipses

    ws = [" ...Potatoes...", " ...", " gut.", " Na…", " z.B."]
    seg = {"start": 0, "end": 5, "text": "x", "words": [{"start": i, "end": i + 1, "word": w} for i, w in enumerate(ws)]}
    out = drop_ellipses([seg, {"start": 5, "end": 6, "text": "...", "words": [{"start": 5, "end": 6, "word": " ..."}]}])
    assert [w["word"] for w in out[0]["words"]] == [" Potatoes", " gut.", " Na", " z.B."] and len(out) == 1
    assert out[0]["text"] == "Potatoes gut. Na z.B."
