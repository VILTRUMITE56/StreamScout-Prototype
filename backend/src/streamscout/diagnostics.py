import importlib.metadata
import shutil
import ssl
import subprocess
import sys

import certifi

from streamscout.errors import ScoutError
from streamscout.media import controlled_ytdlp_args, require_tools


def certificate_health() -> dict:
    """Report CA bundle integrity without disclosing certificate contents or URLs."""
    try:
        context = ssl.create_default_context(cafile=certifi.where())
        count = len(context.get_ca_certs())
    except (OSError, ssl.SSLError):
        count = 0
    return {"available": count > 0, "certificate_count": count}


def collect() -> dict:
    binaries = {}
    tool_args = controlled_ytdlp_args()
    deno = tool_args[-1].removeprefix("deno:") if "--js-runtimes" in tool_args else None
    binaries["deno"] = {"available": deno is not None, "path": deno}
    try:
        ffmpeg, ffprobe = require_tools()
        binaries["ffmpeg"] = {"available": True, "path": ffmpeg}
        binaries["ffprobe"] = {"available": True, "path": ffprobe}
    except ScoutError as exc:
        for name in ("ffmpeg", "ffprobe"):
            binaries[name] = {"available": False, "path": shutil.which(name), "error": exc.message}
    packages = {}
    for name in ("fastapi", "uvicorn", "pydantic", "yt-dlp", "yt-dlp-ejs", "numpy"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    if binaries["ffmpeg"]["available"]:
        try:
            result = subprocess.run([ffmpeg, "-hide_banner", "-encoders"],
                                    capture_output=True, text=True, timeout=10, check=False)
            binaries["ffmpeg"]["libx264"] = result.returncode == 0 and "libx264" in result.stdout
            binaries["ffmpeg"]["aac"] = result.returncode == 0 and " aac " in result.stdout
        except (OSError, subprocess.TimeoutExpired):
            binaries["ffmpeg"]["error"] = "FFmpeg encoder checks could not complete."
    ytdlp_available = packages["yt-dlp"] is not None
    binaries["yt-dlp"] = {"available": ytdlp_available,
                          "path": sys.executable if ytdlp_available else None}
    return {"binaries": binaries, "packages": packages,
            "certificates": certificate_health()}
