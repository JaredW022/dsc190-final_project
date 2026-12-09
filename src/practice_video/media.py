import shutil
import subprocess


def require_tool(name):
    executable = shutil.which(name)
    if executable is None:
        raise ValueError(f"{name} is required for this command. Install FFmpeg and add its bin folder to PATH.")
    return executable


def seek_time(timestamp_ms):
    seconds, milliseconds = divmod(timestamp_ms, 1000)
    return f"{seconds}.{milliseconds:03}"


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


def play(path, timestamp_ms):
    result = subprocess.run(
        [
            require_tool("ffplay"), "-hide_banner", "-nostats", "-loglevel", "error",
            "-autoexit", "-ss", seek_time(timestamp_ms), "-i", str(path),
        ],
        check=False,
    )
    if result.returncode != 0:
        raise ValueError(f"ffplay exited with code {result.returncode}.")
