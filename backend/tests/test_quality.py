import json
import subprocess

import numpy as np

from clipforge.analysis.virality import score_clip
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


def test_tonemap_runs(tmp_path):
    src = tmp_path / "hdr.mkv"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=s=320x180:r=30:d=0.5", "-pix_fmt", "yuv420p10le", "-c:v", "libx264",
                    "-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc", str(src)],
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
