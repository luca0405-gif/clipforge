import pytest

from clipforge.core.errors import ClipError, ErrorCode
from clipforge.sources.url_parser import parse_source


@pytest.mark.parametrize("url,platform,kind,id_", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube", "video", "dQw4w9WgXcQ"),
    ("youtu.be/dQw4w9WgXcQ?t=42", "youtube", "video", "dQw4w9WgXcQ"),
    ("https://youtube.com/shorts/dQw4w9WgXcQ", "youtube", "video", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/live/dQw4w9WgXcQ", "youtube", "live", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/@somechannel/live", "youtube", "live", "@somechannel"),
    ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1", "youtube", "video", "dQw4w9WgXcQ"),
    ("https://www.twitch.tv/videos/2212345678?t=1h2m3s", "twitch", "vod", "2212345678"),
    ("https://www.twitch.tv/SomeStreamer", "twitch", "live", "somestreamer"),
    ("https://clips.twitch.tv/FunnyClipSlug-abc", "twitch", "clip", "FunnyClipSlug-abc"),
    ("https://www.twitch.tv/streamer/clip/FunnyClipSlug-abc", "twitch", "clip", "FunnyClipSlug-abc"),
])
def test_parse(url, platform, kind, id_):
    ref = parse_source(url)
    assert (ref.platform, ref.kind, ref.id) == (platform, kind, id_)


def test_time_hint():
    assert parse_source("https://www.twitch.tv/videos/1?t=1h2m3s").start_hint == 3723
    assert parse_source("youtu.be/dQw4w9WgXcQ?t=42").start_hint == 42


@pytest.mark.parametrize("url,code", [
    ("", ErrorCode.INVALID_URL),
    ("https://vimeo.com/123", ErrorCode.UNSUPPORTED_SITE),
    ("https://www.youtube.com/playlist?list=PL123", ErrorCode.UNSUPPORTED_SITE),
    ("https://www.youtube.com/watch?v=short", ErrorCode.INVALID_URL),
    ("https://www.twitch.tv/directory", ErrorCode.INVALID_URL),
    ("/does/not/exist.mp4", ErrorCode.INVALID_URL),
])
def test_invalid(url, code):
    with pytest.raises(ClipError) as e:
        parse_source(url)
    assert e.value.code == code
