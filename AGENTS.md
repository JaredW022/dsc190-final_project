# DSC 190 Final Project

The project is a planned Python CLI for saving observations at specific moments in personal practice videos, finding those observations across recordings, and replaying the matching moment. Saxophone and cubing are examples. Keep the workflow usable for any recorded activity.

## Planned workflow

The command examples use `your-cli` as a placeholder.

- Register a local video by path and activity with `your-cli add`. Leave the original video in place.
- Use `your-cli mark` to save a timestamp, a note, and an optional still frame. Store the catalog and bookmarks in local SQLite.
- Use `your-cli notes` to list bookmarks and `your-cli search` to find notes by text, with an optional activity filter. For example, `your-cli search "tone" --activity saxophone` should find matching notes across recordings.
- Reopen a bookmark near its saved timestamp. Launching `ffplay` is the simplest proposed approach. A PySide6 review window is optional. Keep the core commands available from the terminal if a window is added.

## Assignment requirements

- Manage the Python package with `uv` and expose a CLI entry point. Verify that a fresh `uv` project can install it with `uv add "git+https://github.com/<owner>/dsc190-final_project.git"` once the public repository is ready.
- Commit as the project develops. Keep personal videos, generated still frames, and local databases out of the public repository.
- Include a short project description and a `Usage` section with example commands in `README.md`.
- Publish a GitHub Pages write-up that explains the problem, demonstrates the workflow, and links to the repository. Include screenshots if a graphical interface is added.
- Prepare `submission.txt` for Gradescope with `option: cli`, `repo: <public GitHub URL>`, and `page: <GitHub Pages URL>` on separate lines.

See the [DSC 190 final project instructions](https://github.com/dsc-courses/dsc190-tools-2026-fa/blob/main/assignments/final_project/README.md).
