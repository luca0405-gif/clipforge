import pytest

from clipforge.core.errors import ErrorCode
from clipforge.sources.ytdlp import map_error


@pytest.mark.parametrize("msg,code", [
    ("ERROR: [youtube] x: This video is DRM protected", ErrorCode.DRM_PROTECTED),
    ("ERROR: The uploader has not made this video available in your country", ErrorCode.GEO_BLOCKED),
    ("ERROR: Sign in to confirm your age. This video may be inappropriate for some users.", ErrorCode.AGE_RESTRICTED),
    ("ERROR: Join this channel to get access to members-only content", ErrorCode.SUBSCRIBER_ONLY),
    ("ERROR: Private video. Sign in if you've been granted access", ErrorCode.PRIVATE_VIDEO),
    ("ERROR: Sign in to confirm you’re not a bot. Use --cookies-from-browser", ErrorCode.LOGIN_REQUIRED),
    ("ERROR: [twitch:stream] foo: The channel is not currently live", ErrorCode.NOT_LIVE),
    ("ERROR: This live event will begin in 3 hours.", ErrorCode.LIVE_NOT_STARTED),
    ("ERROR: Video unavailable", ErrorCode.VIDEO_UNAVAILABLE),
    ("ERROR: HTTP Error 429: Too Many Requests", ErrorCode.RATE_LIMITED),
    ("ERROR: something weird", ErrorCode.DOWNLOAD_FAILED),
])
def test_map_error(msg, code):
    assert map_error(Exception(msg)).code == code
