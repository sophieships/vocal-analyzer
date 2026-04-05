"""History and compare CLI commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import HistoryRow, console, render_comparison, render_history
from vocal_analyzer.storage.json_storage import JsonStorage


def history(
    limit: Annotated[
        int,
        typer.Option("--limit", "-n", help="Number of sessions to show."),
    ] = 10,
) -> None:
    """Show history of past analysis sessions."""
    storage = JsonStorage()
    sessions = storage.list_sessions(limit=limit)

    if not sessions:
        console.print(
            "[dim]No sessions yet. Run 'vocal-analyzer analyze <file>' first.[/dim]"
        )
        raise typer.Exit()

    rows: list[HistoryRow] = []
    for s in sessions:
        date_str = s.timestamp[:10]  # ISO date portion
        rows.append({
            "date": date_str,
            "label": s.label or "—",
            "pitch_median": s.result.pitch.median,
            "formant_dispersion_hz": s.result.formants.formant_dispersion_hz,
            "spectral_tilt": s.result.spectral_tilt,
            "hnr": s.result.harmonicity.mean_hnr_db,
        })

    render_history(rows)


def compare(
    session_ids: Annotated[
        list[str] | None,
        typer.Argument(help="Two session IDs (or file paths) to compare. Prefix match works."),
    ] = None,
    last: Annotated[
        int,
        typer.Option("--last", help="Compare the last N sessions (default: 2)."),
    ] = 2,
) -> None:
    """Compare two analysis sessions side by side."""
    storage = JsonStorage()

    if session_ids and len(session_ids) >= 2:
        # Compare by ID
        session_a = storage.get_session(session_ids[0])
        session_b = storage.get_session(session_ids[1])
        if not session_a:
            console.print(f"[red]Session not found:[/red] {session_ids[0]}")
            raise typer.Exit(1)
        if not session_b:
            console.print(f"[red]Session not found:[/red] {session_ids[1]}")
            raise typer.Exit(1)
    elif session_ids and len(session_ids) == 2:
        # Try as file paths
        from vocal_analyzer.engine.analyzer import analyze_file

        results = []
        for path_str in session_ids:
            path = Path(path_str)
            if path.exists():
                results.append(analyze_file(path))
            else:
                console.print(f"[red]Not found:[/red] {path_str} (not a session ID or file path)")
                raise typer.Exit(1)

        label_a = session_ids[0]
        label_b = session_ids[1]
        render_comparison(label_a, results[0], label_b, results[1])
        return
    else:
        # Compare last N sessions
        sessions = storage.get_latest(n=last)
        if len(sessions) < 2:
            console.print(
                "[dim]Need at least 2 sessions to compare. "
                "Run 'vocal-analyzer analyze <file>' a few times first.[/dim]"
            )
            raise typer.Exit()
        # sessions are most-recent-first, compare oldest to newest
        session_a = sessions[-1]
        session_b = sessions[0]

    label_a = session_a.label or session_a.timestamp[:10]
    label_b = session_b.label or session_b.timestamp[:10]
    render_comparison(label_a, session_a.result, label_b, session_b.result)
