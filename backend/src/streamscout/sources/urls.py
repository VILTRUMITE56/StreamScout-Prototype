"""Canonical public VOD URL validation. No network access occurs here."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from streamscout.errors import ScoutError

YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TWITCH_ID = re.compile(r"^[0-9]+$")


@dataclass(frozen=True)
class SourceRef:
    platform: str
    video_id: str
    canonical_url: str


def normalize_source(raw: str) -> SourceRef:
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ScoutError("UNSUPPORTED_URL", "Provide one supported HTTPS video URL.")
    try:
        url = urlsplit(raw)
        port = url.port
        host = (url.hostname or "").lower().rstrip(".")
    except ValueError as exc:
        raise ScoutError("UNSUPPORTED_URL", "The video URL is malformed.") from exc
    if url.scheme != "https" or not host or port is not None or url.username or url.password:
        raise ScoutError("UNSUPPORTED_URL", "Provide a standard HTTPS video URL.")
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if url.path == "/watch":
            video_id = parse_qs(url.query).get("v", [""])[0]
        elif url.path.startswith("/live/"):
            video_id = url.path.removeprefix("/live/")
        else:
            video_id = ""
        if YOUTUBE_ID.fullmatch(video_id):
            return SourceRef("youtube", video_id, f"https://www.youtube.com/watch?v={video_id}")
    elif host == "youtu.be":
        video_id = url.path.lstrip("/")
        if YOUTUBE_ID.fullmatch(video_id):
            return SourceRef("youtube", video_id, f"https://www.youtube.com/watch?v={video_id}")
    elif host in {"twitch.tv", "www.twitch.tv", "m.twitch.tv"}:
        match = re.fullmatch(r"/videos/([0-9]+)/?", url.path)
        if match and TWITCH_ID.fullmatch(match.group(1)):
            video_id = match.group(1)
            return SourceRef("twitch", video_id, f"https://www.twitch.tv/videos/{video_id}")
    raise ScoutError("UNSUPPORTED_URL", "Only one public YouTube video or Twitch VOD is supported.")
