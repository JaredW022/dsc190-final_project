import sqlite3
from contextlib import closing, contextmanager


SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    activity TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recent_videos (
    video_id INTEGER PRIMARY KEY REFERENCES videos(id) ON DELETE CASCADE,
    visit_order INTEGER NOT NULL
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

CREATE TABLE IF NOT EXISTS annotation_layers (
    bookmark_id INTEGER PRIMARY KEY REFERENCES annotations(bookmark_id) ON DELETE CASCADE,
    base_image BLOB NOT NULL,
    drawing TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS annotation_source_frames (
    bookmark_id INTEGER PRIMARY KEY REFERENCES annotation_layers(bookmark_id) ON DELETE CASCADE,
    clean_image BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS deleted_bookmark_ids (
    id INTEGER PRIMARY KEY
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


def list_recent_videos(connection, limit=5):
    return connection.execute(
        """
        SELECT v.id, v.path, v.activity
        FROM videos AS v LEFT JOIN recent_videos AS r ON r.video_id = v.id
        ORDER BY r.visit_order DESC, v.id DESC
        LIMIT ?
        """,
        (limit,),
    )


def record_video_visit(connection, video_id):
    connection.execute(
        """
        INSERT INTO recent_videos (video_id, visit_order)
        VALUES (?, (SELECT coalesce(max(visit_order), 0) + 1 FROM recent_videos))
        ON CONFLICT(video_id) DO UPDATE SET visit_order = excluded.visit_order
        """,
        (video_id,),
    )


def register_video(connection, path, activity):
    cursor = connection.execute(
        "INSERT INTO videos (path, activity) VALUES (?, ?) ON CONFLICT(path) DO NOTHING",
        (str(path), activity),
    )
    if cursor.rowcount:
        video_id = cursor.lastrowid
        record_video_visit(connection, video_id)
        return video_id, True

    existing = connection.execute(
        "SELECT id, activity FROM videos WHERE path = ?", (str(path),)
    ).fetchone()
    if existing["activity"].casefold() != activity.casefold():
        raise ValueError(f"Video {existing['id']} is already registered under {existing['activity']}.")
    return existing["id"], False


def save_bookmark(connection, video_id, timestamp_ms, note, frame=None):
    cursor = connection.execute(
        """
        INSERT INTO bookmarks (id, video_id, timestamp_ms, note, frame)
        VALUES (
            1 + max(
                coalesce((SELECT max(id) FROM bookmarks), 0),
                coalesce((SELECT max(id) FROM deleted_bookmark_ids), 0)
            ),
            ?, ?, ?, ?
        )
        """,
        (video_id, timestamp_ms, note, frame),
    )
    return cursor.lastrowid


def save_annotation(connection, video_id, timestamp_ms, note, image, *, base_image, drawing):
    bookmark_id = save_bookmark(connection, video_id, timestamp_ms, note)
    connection.execute(
        "INSERT INTO annotations (bookmark_id, image) VALUES (?, ?)",
        (bookmark_id, image),
    )
    insert_annotation_layers(connection, bookmark_id, base_image, drawing)
    return bookmark_id


def insert_annotation_layers(connection, bookmark_id, base_image, drawing):
    return connection.execute(
        """
        INSERT INTO annotation_layers (bookmark_id, base_image, drawing) VALUES (?, ?, ?)
        ON CONFLICT(bookmark_id) DO NOTHING
        """,
        (bookmark_id, base_image, drawing),
    )


def get_annotation(connection, bookmark_id):
    # Annotations saved before editable strokes used the flattened JPEG as their base image.
    return connection.execute(
        """
        SELECT a.bookmark_id, b.timestamp_ms, b.note, a.image AS frame, v.path,
               l.base_image, l.drawing, l.revision, s.clean_image,
               (l.bookmark_id IS NULL OR substr(l.base_image, 1, 2) = X'FFD8') AS has_flattened
        FROM annotations AS a JOIN bookmarks AS b ON b.id = a.bookmark_id
        JOIN videos AS v ON v.id = b.video_id
        LEFT JOIN annotation_layers AS l ON l.bookmark_id = a.bookmark_id
        LEFT JOIN annotation_source_frames AS s ON s.bookmark_id = a.bookmark_id
        WHERE a.bookmark_id = ?
        """,
        (bookmark_id,),
    ).fetchone()


def update_annotation(
    connection, bookmark_id, note, image, *, base_image, drawing, revision, clean_image=None
):
    if revision is None:
        cursor = insert_annotation_layers(connection, bookmark_id, base_image, drawing)
    else:
        cursor = connection.execute(
            """
            UPDATE annotation_layers SET drawing = ?, revision = revision + 1
            WHERE bookmark_id = ? AND revision = ?
            """,
            (drawing, bookmark_id, revision),
        )
    if not cursor.rowcount:
        raise ValueError("This annotation changed in another window. Reopen it to edit the latest version.")

    if clean_image is not None:
        connection.execute(
            "INSERT INTO annotation_source_frames (bookmark_id, clean_image) VALUES (?, ?)",
            (bookmark_id, clean_image),
        )
    connection.execute("UPDATE annotations SET image = ? WHERE bookmark_id = ?", (image, bookmark_id))
    connection.execute("UPDATE bookmarks SET note = ? WHERE id = ?", (note, bookmark_id))


def delete_annotation(connection, bookmark_id, revision):
    cursor = connection.execute(
        """
        DELETE FROM bookmarks
        WHERE id = ? AND EXISTS (
            SELECT 1 FROM annotations AS a
            LEFT JOIN annotation_layers AS l ON l.bookmark_id = a.bookmark_id
            WHERE a.bookmark_id = bookmarks.id AND l.revision IS ?
        )
        """,
        (bookmark_id, revision),
    )
    if not cursor.rowcount:
        raise ValueError("This annotation is unavailable or has changed. Reopen it before deleting.")
    # Keep old links from resolving to a new bookmark if the last bookmark is deleted.
    connection.execute("INSERT INTO deleted_bookmark_ids (id) VALUES (?)", (bookmark_id,))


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
               a.bookmark_id IS NOT NULL AS has_annotation,
               (a.bookmark_id IS NOT NULL AND
                (l.bookmark_id IS NULL OR substr(l.base_image, 1, 2) = X'FFD8')) AS has_flattened,
               v.path, v.activity
        FROM bookmarks AS b JOIN videos AS v ON v.id = b.video_id
        LEFT JOIN annotations AS a ON a.bookmark_id = b.id
        LEFT JOIN annotation_layers AS l ON l.bookmark_id = a.bookmark_id
        WHERE (? IS NULL OR b.video_id = ?)
          AND (? IS NULL OR casefold(v.activity) = ?)
          AND (? IS NULL OR instr(casefold(b.note), ?) > 0)
        ORDER BY b.video_id, b.timestamp_ms, b.id
        """,
        (video_id, video_id, activity, activity, text, text),
    )
