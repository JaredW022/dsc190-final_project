# Take Notes

Save timestamped notes on videos you already have, then search for a specific moment across practice sessions and replay it. The library stores video paths, bookmarks, and optional still frames in a local SQLite database.

## Usage

Launch Take Notes with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.11 through 3.15.

```powershell
uv run practice-video
```

Take Notes opens your library automatically. Press **A** to add a recording or **Q** to quit.

### CLI commands

```powershell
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

### Interactive terminal library

The **Recent** panel shows the last five recordings you added or opened. Below it, the larger **Activity folders** panel contains the whole library. Activity names like `Saxophone` and `saxophone` share a folder. Click a folder or press **Enter** to expand it.

Use **Tab** to switch between panels and search fields, and the **arrow keys** to browse. Double-click a recording or press **W** to watch it. Press **V** to open the selected recording in the review window. Press **A** to add a recording, **M** to bookmark the selected recording, and **Enter** on a bookmark to open it. **R** replays the original moment.

The search fields match bookmarks across recordings. The **Activity regex** field ignores capitalization. For example, `^sax` matches `Saxophone` and `saxophone`. Press **Esc** to return to the selected recording's bookmarks. The terminal interface shares the library with the CLI and review window.

Playback opens in `ffplay` when available. Otherwise, it opens in the [review window](#review-window).

### Watch, replay, and capture still frames

Install [FFmpeg](https://ffmpeg.org/download.html) with `ffplay` and make the executables available on your `PATH`. On Windows, the [Essentials build](https://www.gyan.dev/ffmpeg/builds/#release-builds) includes the player and its `drawtext` filter. The catalog and search commands work without FFmpeg.

```powershell
uv run practice-video watch 1
uv run practice-video mark 1 00:00:18.375 "Try a more gradual crescendo."
uv run practice-video replay 1
uv run practice-video mark 1 0:18 "Save a still of this moment." --frame
uv run practice-video frame 3 "$env:TEMP\phrase.jpg"
```

`watch` opens a video by ID and leaves the terminal available for notes. Press Space in the player to pause and use the time in the upper-left corner when you run `mark`. The time is visible by default on videos in both `watch` and `replay`. Use `--no-timestamp` to hide it. When `ffprobe` is available, the overlay accounts for recordings whose internal timestamps start away from zero.

`replay` uses the bookmark ID printed by `mark` or `search` and starts near the saved timestamp. With `--frame`, a bookmark includes a JPEG, which `frame` can export using that bookmark's ID. Use a different output path if the file already exists.

### Review window

The standard installation includes the graphical review window. Select a recording and press **V**, or open one by ID from the command line.

```powershell
uv run practice-video review 1
```

On Ubuntu or WSL, run the setup from the Take Notes checkout. It installs Qt's system libraries, syncs the Python dependencies, and checks that Qt can load PulseAudio and create a video widget.

```bash
bash scripts/setup-ubuntu.sh
```

If you installed Take Notes with `uv add` in a separate project, run the same setup from that project's directory.

```bash
curl -fLo setup-ubuntu.sh https://raw.githubusercontent.com/JaredW022/dsc190-final_project/main/scripts/setup-ubuntu.sh
bash setup-ubuntu.sh
```

Use **Play** to start. Click or drag the timeline to scrub. **Add bookmark** pauses playback and saves your note at the current position. Click a dot above the timeline or a note in the sidebar to jump back. The window shares the SQLite library with `mark`, `notes`, and `search`. For a separate library, include `--db PATH` before `review`.

### Draw on a frame

In the review window, select **Annotate frame** to pause at the current timestamp. Choose **Freehand** to follow the pointer, **Straight line** to connect the ends of a drag, or **Eraser** to remove editable ink. **Undo stroke** also reverses erasing. Draw on the still, optionally add a note, and select **Save**. The annotation appears on the timeline and in the bookmark list.

Scroll over the still to zoom toward the pointer, up to 400% of **Fit**. Pan with the scrollbars and choose **Fit** to see the whole frame again. The saved image uses the original frame resolution.

Choose **Edit annotation** in the review window or press **Enter** on its row in the terminal to reopen the drawing. You can add strokes, undo saved strokes, and change the note. Saving updates the same bookmark. Choose **Delete annotation** and confirm to remove the bookmark and its drawing.

Earlier JPEG bookmarks are labeled **Flattened annotation**. When the editor finds a matching frame in the original recording, **Eraser** restores the pixels beneath those flattened marks. The first saved restoration keeps a copy of the matching still for later edits. If the source frame is unavailable, the eraser can still remove ink drawn on top.

You can also edit an annotation by bookmark ID or export it as a JPEG.

```powershell
uv run practice-video annotation 1
uv run practice-video frame 1 "annotation.jpg"
```
