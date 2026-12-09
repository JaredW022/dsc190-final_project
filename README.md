# Practice video CLI

Save timestamped notes on videos you already have, then search for a specific moment across practice sessions and replay it. The library stores video paths, bookmarks, and optional still frames in a local SQLite database.

## Usage

From the checkout, use [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 or newer.

```powershell
uv sync
uv run practice-video --help
uv run practice-video add "C:\path\to\practice.mp4" --activity saxophone
uv run practice-video videos
uv run practice-video mark 1 0:18 "Tone thins at the end of the phrase."
uv run practice-video notes --video 1
uv run practice-video search "tone" --activity saxophone
```

Replace the example path with a local clip. Use the video ID printed by `add` in place of `1`. Search looks for a case-insensitive substring in the note. Use `search --activity saxophone` to see all bookmarks for that activity across recordings.

Timestamps accept seconds, `M:SS`, or `H:MM:SS`, with up to three fractional digits. Keep the clip at its registered path so you can revisit it.

The default database is `~/.practice-video/library.sqlite3`. To test with a separate library, put `--db PATH` before the subcommand on every invocation.

### Replay and still frames

Install [FFmpeg](https://ffmpeg.org/download.html) with `ffplay` and make both executables available on your `PATH`. On Windows, the [Essentials build](https://www.gyan.dev/ffmpeg/builds/#release-builds) includes both. The catalog and search commands work without them.

```powershell
uv run practice-video replay 1
uv run practice-video mark 1 0:18 "Try a more gradual crescendo." --frame
uv run practice-video frame 2 "$env:TEMP\phrase.jpg"
```

`replay` uses the bookmark ID printed by `mark` or `search`. It starts playback near the saved timestamp. Use the video ID for `mark` and a timestamp within the clip. With `--frame`, the bookmark includes a JPEG, which `frame` can export to a new file using its bookmark ID. Use a different output path if the file already exists.
