import sqlite3
from contextlib import closing, contextmanager


SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    activity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY,
    video_id INTEGER NOT NULL REFERENCES videos(id),
    timestamp_ms INTEGER NOT NULL CHECK (timestamp_ms >= 0),
    note TEXT NOT NULL,
    frame BLOB
);

CREATE TABLE IF NOT EXISTS annotations (
    bookmark_id INTEGER PRIMARY KEY REFERENCES bookmarks(id) ON DELETE CASCADE,
    image BLOB NOT NULL
);

CREATE INDEX IF NOT EXISTS bookmarks_by_video
    ON bookmarks (video_id, timestamp_ms);
"""


@contextmanager
def open_library(path):
    path = path.expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("casefold", 1, str.casefold, deterministic=True)
        connection.executescript(SCHEMA)
        yield connection


def list_videos(connection, activity):
    return connection.execute(
        """
        SELECT id, path, activity FROM videos
        WHERE (? IS NULL OR casefold(activity) = ?)
        ORDER BY id
        """,
        (activity, activity),
    )


def register_video(connection, path, activity):
    cursor = connection.execute(
        "INSERT INTO videos (path, activity) VALUES (?, ?) ON CONFLICT(path) DO NOTHING",
        (str(path), activity),
    )
    if cursor.rowcount:
        return cursor.lastrowid, True

    existing = connection.execute(
        "SELECT id, activity FROM videos WHERE path = ?", (str(path),)
    ).fetchone()
    if existing["activity"].casefold() != activity.casefold():
        raise ValueError(f"Video {existing['id']} is already registered under {existing['activity']}.")
    return existing["id"], False


def save_bookmark(connection, video_id, timestamp_ms, note, frame=None):
    cursor = connection.execute(
        "INSERT INTO bookmarks (video_id, timestamp_ms, note, frame) VALUES (?, ?, ?, ?)",
        (video_id, timestamp_ms, note, frame),
    )
    return cursor.lastrowid


def save_annotation(connection, video_id, timestamp_ms, note, image):
    bookmark_id = save_bookmark(connection, video_id, timestamp_ms, note)
    connection.execute(
        "INSERT INTO annotations (bookmark_id, image) VALUES (?, ?)",
        (bookmark_id, image),
    )
    return bookmark_id


def get_bookmark_frame(connection, bookmark_id):
    return connection.execute(
        """
        SELECT b.timestamp_ms, b.note, COALESCE(a.image, b.frame) AS frame,
               a.bookmark_id IS NOT NULL AS has_annotation
        FROM bookmarks AS b LEFT JOIN annotations AS a ON a.bookmark_id = b.id
        WHERE b.id = ?
        """,
        (bookmark_id,),
    ).fetchone()


def find_bookmarks(connection, *, video_id=None, activity=None, text=None):
    return connection.execute(
        """
        SELECT b.id, b.video_id, b.timestamp_ms, b.note,
               (b.frame IS NOT NULL OR a.bookmark_id IS NOT NULL) AS has_frame,
               a.bookmark_id IS NOT NULL AS has_annotation, v.path, v.activity
        FROM bookmarks AS b JOIN videos AS v ON v.id = b.video_id
        LEFT JOIN annotations AS a ON a.bookmark_id = b.id
        WHERE (? IS NULL OR b.video_id = ?)
          AND (? IS NULL OR casefold(v.activity) = ?)
          AND (? IS NULL OR instr(casefold(b.note), ?) > 0)
        ORDER BY b.video_id, b.timestamp_ms, b.id
        """,
        (video_id, video_id, activity, activity, text, text),
    )
