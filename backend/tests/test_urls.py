import pytest

from streamscout.errors import ScoutError
from streamscout.sources.urls import normalize_source


@pytest.mark.parametrize("url,platform,video_id", [
    ("https://www.youtube.com/watch?v=abcdefghijk&list=PL123", "youtube", "abcdefghijk"),
    ("https://youtu.be/abcdefghijk?t=4", "youtube", "abcdefghijk"),
    ("https://www.twitch.tv/videos/123456", "twitch", "123456"),
])
def test_valid_urls(url, platform, video_id):
    result = normalize_source(url)
    assert (result.platform, result.video_id) == (platform, video_id)


@pytest.mark.parametrize("url", [
    "http://www.youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com.evil.test/watch?v=abcdefghijk",
    "https://user@www.youtube.com/watch?v=abcdefghijk",
    "https://www.youtube.com:443/watch?v=abcdefghijk",
    "https://www.youtube.com/playlist?list=PL123",
    "https://www.twitch.tv/example",
    "file:///etc/passwd",
])
def test_rejected_urls(url):
    with pytest.raises(ScoutError) as error:
        normalize_source(url)
    assert error.value.code == "UNSUPPORTED_URL"
