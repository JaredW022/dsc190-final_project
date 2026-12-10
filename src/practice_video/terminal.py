import re
import shutil
import sqlite3
import sys
from importlib.util import find_spec
from pathlib import Path

from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.events import Click, DescendantFocus
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Button, Footer, Header, Input, OptionList, Static, Tree
from textual.widgets.option_list import Option

from . import media
from .library import (
    find_bookmarks,
    list_recent_videos,
    list_videos,
    record_video_visit,
    register_video,
    save_bookmark,
)


BLACK_THEME = Theme(
    name="practice-black",
    primary="#81d4d1",
    accent="#81d4d1",
    foreground="#eeeeee",
    background="#000000",
    surface="#0d0d0d",
    panel="#151515",
    error="#ff9999",
    variables={"footer-key-foreground": "#81d4d1"},
)


class EntryDialog(ModalScreen[int | None]):
    BINDINGS = [("escape", "dismiss", "Cancel")]

    def __init__(self, heading, first_label, second_label, save_entry):
        super().__init__()
        self.heading = heading
        self.first_label = first_label
        self.second_label = second_label
        self.save_entry = save_entry

    def compose(self) -> ComposeResult:
        with Vertical(id="entry-dialog"):
            yield Static(self.heading, classes="panel-title", markup=False)
            yield Static(self.first_label, markup=False)
            yield Input(id="entry-first")
            yield Static(self.second_label, markup=False)
            yield Input(id="entry-second")
            yield Static("", id="entry-error", markup=False)
            with Horizontal(id="entry-actions"):
                yield Button("Save", id="entry-save", variant="primary")
                yield Button("Cancel", id="entry-cancel")

    @on(Input.Submitted, "#entry-first")
    def focus_second(self):
        self.query_one("#entry-second").focus()

    @on(Input.Submitted, "#entry-second")
    @on(Button.Pressed, "#entry-save")
    def submit(self):
        first = self.query_one("#entry-first", Input).value.strip()
        second = self.query_one("#entry-second", Input).value.strip()
        try:
            if not first or not second:
                raise ValueError("Fill in both fields.")
            entry_id = self.save_entry(first, second)
        except (OSError, ValueError, sqlite3.Error) as error:
            self.query_one("#entry-error", Static).update(str(error))
            return
        self.dismiss(entry_id)

    @on(Button.Pressed, "#entry-cancel")
    def cancel(self):
        self.dismiss()


class LibraryApp(App[None]):
    TITLE = "Practice video"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        ("a", "add_recording", "Add"),
        ("m", "mark", "Bookmark"),
        ("w", "watch", "Watch"),
        ("v", "review_recording", "Review"),
        ("r", "replay", "Replay"),
        ("slash", "focus_search", "Search"),
        ("escape", "clear_search", "Clear"),
        ("q", "quit", "Quit"),
    ]

    CSS = """
    Screen { background: $background; color: $foreground; }
    Header, Footer { background: $panel; color: $foreground; }
    #filters { height: 3; padding: 0 1; margin: 1 0; }
    #note-search { width: 2fr; margin-right: 1; }
    #activity-filter { width: 1fr; }
    #library { height: 1fr; padding: 0 1; }
    .panel { height: 1fr; border: round #3a3a3a; background: $surface; padding: 0 1; }
    .panel:focus-within { border: round $primary; }
    #recordings-column { width: 36%; height: 1fr; margin-right: 1; }
    #recordings-column .panel { border-title-style: bold; }
    #recent-panel { height: 4fr; margin-bottom: 1; }
    #activities-panel { height: 5fr; }
    #bookmarks-panel { width: 1fr; }
    .panel-title { text-style: bold; color: $foreground; height: auto; margin-bottom: 1; }
    OptionList, Tree { height: 1fr; background: $surface; border: none; padding: 0; }
    Tree > .tree--cursor { background: $surface; color: $foreground; }
    OptionList > .option-list--option-highlighted, Tree.active > .tree--cursor {
        background: #203434; color: $foreground;
    }
    #note-details {
        height: 5; margin: 1 1 0 1; padding: 0 1; background: $panel;
        border: round #3a3a3a;
    }
    #note-text { height: auto; }
    EntryDialog { align: center middle; background: $background 70%; }
    #entry-dialog {
        width: 64; max-width: 95%; height: auto; padding: 1 2;
        border: round $primary; background: $surface;
    }
    #entry-error { color: $error; min-height: 1; height: auto; }
    #entry-actions { height: 3; }
    #entry-actions Button { margin-right: 1; }
    """

    def __init__(self, connection, db_path):
        super().__init__()
        self.register_theme(BLACK_THEME)
        self.theme = BLACK_THEME.name
        self.connection = connection
        self.db_path = db_path
        self.recording_rows = {}
        self.bookmark_rows = []
        self.activity_pattern_error = None

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="filters"):
            yield Input(placeholder="Search notes across recordings", id="note-search", classes="filter")
            yield Input(placeholder="Activity regex", id="activity-filter", classes="filter")
        with Horizontal(id="library"):
            with Vertical(id="recordings-column"):
                with Vertical(id="recent-panel", classes="panel") as panel:
                    panel.border_title = "Recent"
                    recent = Tree("Recent", id="recent", classes="recording-list active")
                    recent.show_root = False
                    yield recent
                with Vertical(id="activities-panel", classes="panel") as panel:
                    panel.border_title = "Activity folders"
                    activities = Tree("Activity folders", id="activities", classes="recording-list")
                    activities.show_root = False
                    activities.guide_depth = 2
                    yield activities
            with Vertical(id="bookmarks-panel", classes="panel"):
                yield Static("Bookmarks", id="bookmarks-heading", classes="panel-title")
                yield OptionList(id="bookmarks")
        with VerticalScroll(id="note-details"):
            yield Static(id="note-text", markup=False)
        yield Footer()

    def on_mount(self):
        self.data_version = self.connection.execute("PRAGMA data_version").fetchone()[0]
        self.active_recordings = self.query_one("#recent", Tree)
        self.load_recordings()
        self.active_recordings.focus()
        self.set_interval(1, self.refresh_library)

    def refresh_library(self):
        if self.screen.is_modal:
            return
        version = self.connection.execute("PRAGMA data_version").fetchone()[0]
        if version == self.data_version:
            return
        self.data_version = version
        self.reload_recordings()

    def reload_recordings(self):
        bookmark = self.selected_bookmark()
        self.load_recordings(bookmark_id=bookmark["id"] if bookmark is not None else None)

    def selected_recording(self):
        node = self.active_recordings.cursor_node
        return self.recording_rows.get(node.data) if node is not None else None

    def selected_bookmark(self):
        index = self.query_one("#bookmarks", OptionList).highlighted
        return self.bookmark_rows[index] if index is not None else None

    def load_recordings(self, selected_id=None, bookmark_id=None):
        recent = self.query_one("#recent", Tree)
        activities = self.query_one("#activities", Tree)
        previous_recent = recent.cursor_node.data if recent.cursor_node is not None else None
        previous_activity = activities.cursor_node.data if activities.cursor_node is not None else None
        folders_open = {node.data for node in activities.root.children if node.is_expanded}
        for tree in (recent, activities):
            tree.move_cursor(None)
            tree.clear()

        self.recording_rows = {row["id"]: row for row in list_videos(self.connection, None)}
        activity_nodes = {}
        for row in sorted(self.recording_rows.values(), key=lambda row: row["activity"].casefold()):
            key = row["activity"].casefold()
            folder = activity_nodes.get(key)
            if folder is None:
                folder = activities.root.add(Text(row["activity"]), key, expand=key in folders_open)
                activity_nodes[key] = folder
            activity_nodes[row["id"]] = folder.add_leaf(Text(Path(row["path"]).name), row["id"])

        recent_nodes = {}
        for row in list_recent_videos(self.connection):
            label = Text.assemble(Path(row["path"]).name, (f"  [{row['activity']}]", "dim"))
            recent_nodes[row["id"]] = recent.root.add_leaf(label, row["id"])

        recent_target = recent_nodes.get(previous_recent)
        activity_target = activity_nodes.get(previous_activity)
        move_focus = selected_id is not None or self.active_recordings.has_focus
        if selected_id is None and self.active_recordings is recent and recent_target is None:
            selected_id = previous_recent
        if selected_id in self.recording_rows:
            if selected_id in recent_nodes:
                recent_target = recent_nodes[selected_id]
                self.activate_recordings(recent)
            else:
                activity_target = activity_nodes[selected_id]
                activity_target.parent.expand()
                self.activate_recordings(activities)

        for tree, target in ((recent, recent_target), (activities, activity_target)):
            first = tree.get_node_at_line(0)  # Lay out the new nodes before restoring the cursor.
            tree.move_cursor(target if target is not None and target.line >= 0 else first)
        if move_focus:
            self.active_recordings.focus()
        self.load_bookmarks(bookmark_id)

    def load_bookmarks(self, selected_id=None):
        note = self.query_one("#note-search", Input).value.strip().casefold() or None
        activity = self.query_one("#activity-filter", Input).value.strip()
        recording = self.selected_recording()
        search = bool(note or activity)
        self.activity_pattern_error = None
        self.bookmark_rows = []
        try:
            pattern = re.compile(activity, re.IGNORECASE) if activity else None
        except re.error as error:
            self.activity_pattern_error = error.msg
        else:
            if search or recording is not None:
                rows = find_bookmarks(
                    self.connection, video_id=None if search else recording["id"], text=note
                )
                self.bookmark_rows = [
                    row for row in rows if pattern is None or pattern.search(row["activity"])
                ]

        heading = self.query_one("#bookmarks-heading", Static)
        heading.update("Search results" if search else "Bookmarks")
        bookmarks = self.query_one("#bookmarks", OptionList)
        options = []
        for row in self.bookmark_rows:
            prompt = Text(overflow="ellipsis", no_wrap=True)
            prompt.append(media.format_timestamp(row["timestamp_ms"]), style=f"bold {BLACK_THEME.accent}")
            if row["has_flattened"]:
                prompt.append("  · Flattened annotation", style="bold")
            elif row["has_annotation"]:
                prompt.append("  · Annotation", style="bold")
            prompt.append("  " + Path(row["path"]).name, style="dim")
            if row["note"]:
                prompt.append("\n" + " ".join(row["note"].split()))
            options.append(Option(prompt, id=str(row["id"])))
        bookmarks.set_options(options)
        bookmarks.highlighted = next(
            (index for index, row in enumerate(self.bookmark_rows) if row["id"] == selected_id),
            0 if self.bookmark_rows else None,
        )
        self.show_note()

    def activate_recordings(self, tree):
        self.active_recordings.remove_class("active")
        self.active_recordings = tree
        tree.add_class("active")

    @on(DescendantFocus, ".recording-list")
    def focus_recording_list(self, event: DescendantFocus):
        if event.widget is not self.active_recordings:
            self.activate_recordings(event.widget)
            self.filter_bookmarks()

    @on(Tree.NodeHighlighted, ".recording-list")
    def highlight_recording(self, event: Tree.NodeHighlighted):
        if event.control is self.active_recordings:
            self.filter_bookmarks()

    @on(Input.Changed, ".filter")
    def filter_bookmarks(self):
        bookmark = self.selected_bookmark()
        self.load_bookmarks(bookmark["id"] if bookmark is not None else None)

    @on(Tree.NodeSelected, ".recording-list")
    def select_recording_node(self, event: Tree.NodeSelected):
        if event.node.data in self.recording_rows:
            self.focus_bookmarks()

    @on(Input.Submitted, ".filter")
    def focus_bookmarks(self):
        self.query_one("#bookmarks").focus()

    @on(OptionList.OptionHighlighted, "#bookmarks")
    def show_note(self):
        row = self.selected_bookmark()
        details = self.query_one("#note-details", VerticalScroll)
        if row is not None:
            heading = f"{media.format_timestamp(row['timestamp_ms'])}  {Path(row['path']).name}  [{row['activity']}]"
            message = Text.assemble((heading, "bold"), "\n", row["note"])
            if row["has_flattened"]:
                message.append("\nFlattened annotation. Enter opens the editor.")
            elif row["has_annotation"]:
                message.append("\nEnter opens the annotation editor.")
        elif self.activity_pattern_error:
            message = Text(f"Invalid activity regex ({self.activity_pattern_error}).", style="bold")
        elif not self.recording_rows:
            message = Text("Press A to add a recording.")
        elif any(field.value.strip() for field in self.query(".filter").results(Input)):
            message = Text("No matches. Press Esc to clear the filters.")
        elif self.selected_recording() is None:
            message = Text("Select a recording to see its bookmarks.")
        else:
            message = Text("No bookmarks to show. Press M to add one to the selected recording.")
        self.query_one("#note-text", Static).update(message)
        details.scroll_home(animate=False)

    def action_focus_search(self):
        self.query_one("#note-search").focus()

    def action_clear_search(self):
        self.query_one("#note-search", Input).value = ""
        self.query_one("#activity-filter", Input).value = ""
        self.active_recordings.focus()

    def action_add_recording(self):
        def save(path, activity):
            if path.startswith('"') and path.endswith('"'):
                path = path[1:-1]
            path = media.require_file(Path(path))
            with self.connection:
                video_id, _ = register_video(self.connection, path, activity)
            return video_id

        def saved(video_id):
            if video_id is not None:
                self.load_recordings(video_id)
                self.notify("Recording available in the library.")

        self.push_screen(EntryDialog("Add recording", "File path", "Activity", save), saved)

    def action_mark(self):
        recording = self.selected_recording()
        if recording is None:
            message = "Select a recording first." if self.recording_rows else "Add a recording first."
            self.notify(message, severity="warning")
            return

        def save(timestamp, note):
            timestamp_ms = media.parse_timestamp(timestamp)
            with self.connection:
                return save_bookmark(self.connection, recording["id"], timestamp_ms, note)

        def saved(bookmark_id):
            if bookmark_id is not None:
                self.load_bookmarks(bookmark_id)
                self.notify("Bookmark saved.")

        name = Path(recording["path"]).name
        self.push_screen(
            EntryDialog(f"Add bookmark · {name}", "Timestamp (e.g. 0:18)", "Note", save),
            saved,
        )

    def launch_review(self, *arguments):
        try:
            if not find_spec("PySide6") or not find_spec("PySide6.QtMultimediaWidgets"):
                raise ValueError(
                    "Install the review extra with 'uv sync --extra tui --extra review'."
                )
            media.launch_background(
                [sys.executable, "-m", "practice_video.cli", "--db", str(self.db_path), *arguments]
            )
        except (ImportError, OSError, ValueError) as error:
            self.notify(str(error), severity="error", markup=False)

    def play_recording(self, row, video_id, timestamp_ms=0):
        try:
            path = media.require_file(Path(row["path"]))
            if shutil.which("ffplay"):
                media.play(path, timestamp_ms, background=True)
                with self.connection:
                    record_video_visit(self.connection, video_id)
                self.reload_recordings()
            else:
                self.launch_review(
                    "review", str(video_id), "--play-from", media.format_timestamp(timestamp_ms)
                )
        except (OSError, ValueError, sqlite3.Error) as error:
            self.notify(str(error), severity="error", markup=False)

    @on(Click, ".recording-list")
    def open_recording_on_double_click(self, event: Click):
        line = event.style.meta.get("line")
        if event.button == 1 and event.chain == 2 and line is not None:
            node = event.control.get_node_at_line(line)
            if node is not None and node.data in self.recording_rows:
                self.play_recording(self.recording_rows[node.data], node.data)

    def action_watch(self):
        row = self.selected_recording()
        if row is not None:
            self.play_recording(row, row["id"])

    def action_review_recording(self):
        row = self.selected_recording()
        if row is not None:
            self.launch_review("review", str(row["id"]))

    @on(OptionList.OptionSelected, "#bookmarks")
    def open_bookmark(self):
        row = self.selected_bookmark()
        if row is not None and row["has_annotation"]:
            self.launch_review("annotation", str(row["id"]))
        else:
            self.action_replay()

    def action_replay(self):
        row = self.selected_bookmark()
        if row is not None:
            self.play_recording(row, row["video_id"], row["timestamp_ms"])
