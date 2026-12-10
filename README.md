# Take Notes

Take Notes is meant to be an interface, designed to be an organized way to annotate videos on your computer. From this, you can add notes to specific time stamps within a video, annotate on still frames, grouped by activities. This allows for reference ease of reference to things that you were actively working on, as well as for noted comparison between two different videos. 

[Source code on GitHub](https://github.com/JaredW022/dsc190-final_project)

## Usage

Take Notes uses [uv](https://docs.astral.sh/uv/getting-started/installation/) and Python 3.10 or newer. The graphical review window is installed automatically on Python 3.10 through 3.15.

### Install and launch

Open a terminal in a new folder and install Take Notes into a `uv` project.

```bash
uv init --bare
uv add "git+https://github.com/JaredW022/dsc190-final_project.git"
```

On Ubuntu, including Ubuntu under WSL, complete the [one-time setup](#ubuntu-setup) before opening the graphical review window.

Launch Take Notes from your installation folder or source checkout.

```powershell
uv run practice-video
```

Take Notes opens your library automatically. Use **Tab** to move between panels and **Q** to quit.

![Take Notes terminal library with recent recordings, activity folders, and timestamped bookmarks](images/command_line_interface.png)

### Add and review a recording

1. Press **A** and enter the file path and an activity such as `Saxophone`. The recording stays in its original folder.

   ![Add recording dialog with file path and activity fields](images/adding_file_path.png)

2. Select the recording in **Recent** or expand its group under **Activity folders**. Click a folder or press **Enter** to expand it. Activity names such as `Saxophone` and `saxophone` share a folder.
3. Press **V** to open the review window. Use **Play** to listen or watch, and drag the timeline to scrub.
4. Choose **Add bookmark** at a moment you want to revisit. Playback pauses while you write the note. Click a dot on the timeline or a bookmark in the sidebar to jump back to that moment.

![Review window with a video timeline and a sidebar of annotations for the selected recording](images/whole_video_annotations.png)

For quick playback from the terminal interface, double-click a recording or press **W**. Take Notes opens `ffplay` when available and otherwise uses the review window. Press **R** on a bookmark to replay its original moment.

### Annotate a still frame

Choose **Annotate frame** in the review window to pause at the current timestamp. Draw with **Freehand** or **Straight line**, remove ink with **Eraser**, and use **Undo stroke** to reverse a change. Scroll over the still to zoom, pan with the scrollbars, and choose **Fit** to return to the full frame.

![Annotation editor with drawn lines and a written note on a paused practice frame](images/annotation_example.png)

Choose **Save** to add the drawing and its optional note as a bookmark. To revise it later, choose **Edit annotation** in the review window or press **Enter** on the annotation in the terminal interface. **Delete annotation** removes the bookmark and drawing after confirmation.

Older drawings saved as a single image are marked **Flattened annotation**. If Take Notes can recover the matching frame from the original recording, the eraser can restore the pixels beneath the old marks. New ink can be erased directly.

### Find and compare moments across recordings

If you’re choosing between two saxophone takes, search for `tone` in **Search notes across recordings** and enter `^sax` in **Activity regex**. The results show the matching note, timestamp, and recording. Replay a result to hear the moment, then do the same with a bookmark from the other take. Activity matching ignores capitalization. Press **Esc** to clear the search.

### Ubuntu setup

The setup uses `sudo` to install Qt's audio and display libraries through `apt`. It then syncs Python dependencies with `uv` and verifies that Qt can create a video widget.

From the project where you installed Take Notes with `uv add`, download and run the setup script.

```bash
curl -fLo setup-ubuntu.sh https://raw.githubusercontent.com/JaredW022/dsc190-final_project/main/scripts/setup-ubuntu.sh
bash setup-ubuntu.sh
```

From a Take Notes source checkout, run the included script.

```bash
bash scripts/setup-ubuntu.sh
```

### Command-line reference

The commands use the same library as the interface. Run `uv run practice-video --help` for all commands. Take Notes stores the library in `~/.practice-video/library.sqlite3`. To use a separate library, pass `--db PATH` before the subcommand.

```powershell
uv run practice-video add "C:\path\to\practice.mp4" --activity saxophone
uv run practice-video videos
uv run practice-video mark 1 0:18 "Tone thins at the end of the phrase."
uv run practice-video notes --video 1
uv run practice-video search "tone" --activity saxophone
uv run practice-video review 1
uv run practice-video annotation 1
```

Use the video ID shown by `add` or `videos` for `mark`, `notes`, and `review`. Use a bookmark ID from `notes` or `search` for `annotation`, `replay`, and `frame`. Timestamps accept seconds, `M:SS`, or `H:MM:SS`, with up to three fractional digits.

Install [FFmpeg](https://ffmpeg.org/download.html) and make its tools available on your `PATH`. `watch` and `replay` use `ffplay`, and `mark --frame` uses `ffmpeg`. The video player shows the elapsed time by default. Use `--no-timestamp` to hide it.

```powershell
uv run practice-video watch 1
uv run practice-video replay 1
uv run practice-video mark 1 0:18 "Save a still of this moment." --frame
uv run practice-video frame 3 "still.jpg"
```
