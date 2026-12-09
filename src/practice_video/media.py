import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


TIMESTAMP = re.compile(
    r"(?:[0-9]{1,9}|[0-9]{1,9}:[0-5][0-9]|[0-9]{1,9}:[0-5][0-9]:[0-5][0-9])"
    r"(?:\.[0-9]{1,3})?"
)


def parse_timestamp(value):
    if not TIMESTAMP.fullmatch(value):
        raise ValueError("use seconds, M:SS, or H:MM:SS, with optional milliseconds")
    whole, _, fraction = value.partition(".")
    seconds = 0
    for part in whole.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds * 1000 + int(fraction.ljust(3, "0"))


def require_file(path):
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Video file not found: {path}")
    return path


def require_tool(name):
    executable = shutil.which(name)
    if executable is None:
        raise ValueError(f"{name} is required for this command. Install FFmpeg and add its bin folder to PATH.")
    return executable


def seek_time(timestamp_ms):
    seconds, milliseconds = divmod(timestamp_ms, 1000)
    return f"{seconds}.{milliseconds:03}"


def format_timestamp(timestamp_ms):
    seconds, fraction = divmod(timestamp_ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    stamp = f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
    return f"{stamp}.{fraction:03}".rstrip("0") if fraction else stamp


def capture_frame(path, timestamp_ms):
    result = subprocess.run(
        [
            require_tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error",
            "-ss", seek_time(timestamp_ms), "-i", str(path),
            "-map", "0:V:0", "-frames:v", "1", "-c:v", "mjpeg",
            "-f", "image2pipe", "pipe:1",
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.decode(errors="replace").strip()
        raise ValueError(f"Could not capture a still frame. {message}".rstrip())
    if not result.stdout:
        raise ValueError("No video frame at that timestamp. Try an earlier point in the clip.")
    return result.stdout


def probe_media(path):
    # FFprobe is optional. Playback still works with an ffplay-only install.
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return {}
    try:
        result = subprocess.run(
            [
                ffprobe, "-v", "error", "-select_streams", "V",
                "-show_entries", "stream=index:format=start_time", "-of", "json", str(path),
            ],
            capture_output=True,
            check=True,
            timeout=5,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def timestamp_overlay(ffplay, path):
    metadata = probe_media(path)
    if metadata.get("streams") == []:
        return None

    filters = subprocess.run(
        [ffplay, "-hide_banner", "-filters"], capture_output=True, text=True, errors="replace"
    )
    if not any(line.split()[1:2] == ["drawtext"] for line in filters.stdout.splitlines()):
        print("This ffplay build lacks the timestamp overlay. Playing without it.", file=sys.stderr)
        return None

    # The player seeks relative to the container's start. Its filters see source timestamps.
    try:
        start = float(metadata.get("format", {}).get("start_time", 0))
    except (TypeError, ValueError):
        start = 0.0
    offset = -start if math.isfinite(start) else 0.0

    font_option = ""
    if os.name == "nt":
        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "consola.ttf"
        if font.is_file():
            escaped_font = font.as_posix().replace(":", r"\:")
            font_option = f"fontfile='{escaped_font}':"

    return (
        rf"drawtext={font_option}text='%{{pts\:hms\:{offset:.6f}}}':"
        "x=16:y=16:fontsize=28:fontcolor=white:box=1:boxcolor=black@0.7:boxborderw=4"
    )


def launch_background(command):
    return subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def play(path, timestamp_ms=0, *, show_timestamp=True, background=False):
    ffplay = require_tool("ffplay")
    command = [ffplay, "-hide_banner", "-nostats", "-loglevel", "error", "-autoexit"]
    if timestamp_ms:
        command.extend(["-ss", seek_time(timestamp_ms)])
    if show_timestamp:
        overlay = timestamp_overlay(ffplay, path)
        if overlay is not None:
            command.extend(["-vf", overlay])
    command.extend(["-i", str(path)])

    if background:
        launch_background(command)
        return

    result = subprocess.run(
        command,
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"ffplay exited with code {result.returncode}.")
