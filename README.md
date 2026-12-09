# Practice video CLI

Save timestamped notes on videos you already have, then search for a specific moment across practice sessions. The library stores video paths and bookmarks in a local SQLite database.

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
