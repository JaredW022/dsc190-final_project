import argparse
import sqlite3
import sys
from pathlib import Path

from . import media
from .library import (
    find_bookmarks,
    get_annotation,
    get_bookmark_frame,
    list_videos,
    open_library,
    record_video_visit,
    register_video,
    save_bookmark,
)
from .media import format_timestamp, require_file


def parse_timestamp(value):
    try:
        return media.parse_timestamp(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def nonempty(value):
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("enter a non-empty value")
    return value


def record_id(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("enter a positive integer ID") from error
    if not 0 < number <= 2**63 - 1:
        raise argparse.ArgumentTypeError("enter a positive integer ID within the SQLite range")
    return number


def add_video(connection, args):
    path = require_file(args.path)
    video_id, created = register_video(connection, path, args.activity)
    if created:
        print(f"Added video {video_id} [{args.activity}]: {path}")
    else:
        print(f"Already registered as video {video_id}: {path}")


def get_video(connection, video_id):
    row = connection.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    if row is None:
        raise ValueError(f"No video with ID {video_id}. Run 'practice-video videos' to list IDs.")
    return row


def show_videos(connection, args):
    activity = args.activity.casefold() if args.activity else None
    rows = list_videos(connection, activity).fetchall()
    if not rows:
        print("No matching videos.")
    for row in rows:
        print(f"Video {row['id']} [{row['activity']}]: {row['path']}")


def mark(connection, args):
    video = get_video(connection, args.video)
    frame = None
    if args.frame:
        frame = media.capture_frame(require_file(Path(video["path"])), args.timestamp)
    bookmark_id = save_bookmark(connection, args.video, args.timestamp, args.note, frame)
    print(f"Saved bookmark {bookmark_id} at {format_timestamp(args.timestamp)}.")


def show_bookmarks(rows):
    found = False
    for row in rows:
        found = True
        frame = ""
        if row["has_flattened"]:
            frame = " | flattened annotation"
        elif row["has_annotation"]:
            frame = " | annotation"
        elif row["has_frame"]:
            frame = " | still frame"
        print(
            f"Bookmark {row['id']} | Video {row['video_id']} [{row['activity']}] | "
            f"{Path(row['path']).name} | {format_timestamp(row['timestamp_ms'])}{frame}"
        )
        if row["note"]:
            print(f"  {row['note']}")
    if not found:
        print("No matching bookmarks.")


def notes(connection, args):
    if args.video is not None:
        get_video(connection, args.video)
    show_bookmarks(find_bookmarks(connection, video_id=args.video))


def search(connection, args):
    if args.text is None and args.activity is None:
        raise ValueError("Enter note text, --activity, or both.")
    activity = args.activity.casefold() if args.activity else None
    text = args.text.casefold() if args.text else None
    show_bookmarks(find_bookmarks(connection, activity=activity, text=text))


def watch(connection, args):
    video = get_video(connection, args.video)
    path = require_file(Path(video["path"]))
    media.play(path, show_timestamp=args.show_timestamp, background=True)
    record_video_visit(connection, args.video)
    print(f"Opened {path.name}. Press Space in the player to pause.")


def load_review():
    try:
        from . import review as review_ui
    except ModuleNotFoundError as error:
        if error.name != "PySide6":
            raise
        raise ValueError(
            "The review window needs PySide6. Run this command with 'uv run --extra review' "
            "using Python 3.11 through 3.15."
        ) from error
    return review_ui


def review(connection, args):
    video = get_video(connection, args.video)
    path = require_file(Path(video["path"]))
    review_ui = load_review()
    with connection:
        record_video_visit(connection, args.video)
    review_ui.run_review(connection, args.video, path, play_from=args.play_from)


def edit_annotation(connection, args):
    row = get_annotation(connection, args.bookmark)
    if row is None:
        if get_bookmark_frame(connection, args.bookmark) is None:
            raise ValueError(f"No bookmark with ID {args.bookmark}.")
        raise ValueError(f"Bookmark {args.bookmark} has no annotation.")
    load_review().run_annotation(connection, row)


def terminal_interface(connection, args):
    try:
        from .terminal import LibraryApp
    except ModuleNotFoundError as error:
        if error.name not in {"textual", "rich"}:
            raise
        raise ValueError(
            "The terminal interface needs Textual. Run 'uv sync' from the project checkout."
        ) from error
    LibraryApp(connection, args.db.expanduser().resolve()).run()


def replay(connection, args):
    row = connection.execute(
        """
        SELECT b.video_id, b.timestamp_ms, v.path
        FROM bookmarks AS b JOIN videos AS v ON v.id = b.video_id
        WHERE b.id = ?
        """,
        (args.bookmark,),
    ).fetchone()
    if row is None:
        raise ValueError(f"No bookmark with ID {args.bookmark}.")
    path = require_file(Path(row["path"]))
    print(f"Opening {path.name} at {format_timestamp(row['timestamp_ms'])}.", flush=True)
    media.play(path, row["timestamp_ms"], show_timestamp=args.show_timestamp)
    record_video_visit(connection, row["video_id"])


def export_frame(connection, args):
    row = get_bookmark_frame(connection, args.bookmark)
    if row is None:
        raise ValueError(f"No bookmark with ID {args.bookmark}.")
    if row["frame"] is None:
        raise ValueError(f"Bookmark {args.bookmark} has no still frame.")
    destination = args.output.expanduser()
    with destination.open("xb") as file:
        file.write(row["frame"])
    print(f"Exported still frame to {destination}.")


def make_parser():
    parser = argparse.ArgumentParser(
        prog="practice-video",
        description="Take Notes saves timestamped notes and finds them across local recordings.",
        epilog="Run practice-video without a subcommand to open the terminal interface.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path("~/.practice-video/library.sqlite3"),
        help="library file (default: ~/.practice-video/library.sqlite3)",
    )
    parser.set_defaults(handler=terminal_interface)
    commands = parser.add_subparsers(dest="command")

    add = commands.add_parser("add", help="register a local video")
    add.add_argument("path", type=Path)
    add.add_argument("--activity", required=True, type=nonempty)
    add.set_defaults(handler=add_video)

    videos = commands.add_parser("videos", help="list videos and their IDs")
    videos.add_argument("--activity", type=nonempty)
    videos.set_defaults(handler=show_videos)

    bookmark = commands.add_parser("mark", help="save a note at a timestamp")
    bookmark.add_argument("video", metavar="VIDEO_ID", type=record_id)
    bookmark.add_argument("timestamp", type=parse_timestamp, help="seconds, M:SS, or H:MM:SS")
    bookmark.add_argument("note", type=nonempty)
    bookmark.add_argument("--frame", action="store_true", help="capture a JPEG still frame with ffmpeg")
    bookmark.set_defaults(handler=mark)

    listing = commands.add_parser("notes", help="list bookmarks")
    listing.add_argument("--video", metavar="VIDEO_ID", type=record_id)
    listing.set_defaults(handler=notes)

    lookup = commands.add_parser("search", help="search bookmarks across videos")
    lookup.add_argument("text", nargs="?", type=nonempty)
    lookup.add_argument("--activity", type=nonempty)
    lookup.set_defaults(handler=search)

    terminal = commands.add_parser("tui", help="browse and write bookmarks in the terminal")
    terminal.set_defaults(handler=terminal_interface)

    viewer = commands.add_parser("watch", help="open a recording while keeping the terminal available")
    viewer.add_argument("video", metavar="VIDEO_ID", type=record_id)
    viewer.set_defaults(handler=watch)

    editor = commands.add_parser("review", help="scrub a recording and save bookmarks in a window")
    editor.add_argument("video", metavar="VIDEO_ID", type=record_id)
    editor.add_argument(
        "--play-from", metavar="TIMESTAMP", type=parse_timestamp,
        help="start playback automatically at a timestamp",
    )
    editor.set_defaults(handler=review)

    player = commands.add_parser("replay", help="open a bookmarked moment in ffplay")
    player.add_argument("bookmark", metavar="BOOKMARK_ID", type=record_id)
    player.set_defaults(handler=replay)

    for playback in (viewer, player):
        playback.add_argument(
            "--no-timestamp", dest="show_timestamp", action="store_false",
            help="hide the elapsed time on the video",
        )

    annotation = commands.add_parser("annotation", help="edit a saved frame annotation")
    annotation.add_argument("bookmark", metavar="BOOKMARK_ID", type=record_id)
    annotation.set_defaults(handler=edit_annotation)

    frame = commands.add_parser("frame", help="export a saved still frame or annotation as a JPEG")
    frame.add_argument("bookmark", metavar="BOOKMARK_ID", type=record_id)
    frame.add_argument("output", metavar="OUTPUT.jpg", type=Path)
    frame.set_defaults(handler=export_frame)
    return parser


def main(argv=None):
    args = make_parser().parse_args(argv)
    try:
        with open_library(args.db) as connection:
            args.handler(connection, args)
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"practice-video: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
