"""History and compare CLI commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import HistoryRow, console, render_comparison, render_history
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.jobs import Job, JobStore


def _analysis_from_job(job: Job) -> AnalysisResult:
    if not job.result or "analysis" not in job.result:
        raise ValueError(f"Session {job.id} has no analysis result.")
    return AnalysisResult.from_dict(job.result["analysis"])


def _list_sessions(store: JobStore, *, limit: int) -> list[Job]:
    jobs, _ = store.list(
        kind="analyze",
        status="done",
        label_set=True,
        limit=limit,
    )
    return jobs


def _get_session(store: JobStore, session_id: str) -> Job | None:
    if job := store.get(session_id):
        return job
    jobs, _ = store.list(kind="analyze", status="done", label_set=True, limit=10_000)
    matches = [job for job in jobs if job.id.startswith(session_id)]
    return matches[0] if len(matches) == 1 else None


def history(
    limit: Annotated[
        int,
        typer.Option("--limit", "-n", help="Number of sessions to show."),
    ] = 10,
) -> None:
    """Show history of past analysis sessions."""
    storage = JobStore()
    sessions = _list_sessions(storage, limit=limit)

    if not sessions:
        console.print(
            "[dim]No sessions yet. Run 'vocal-analyzer analyze <file>' first.[/dim]"
        )
        raise typer.Exit()

    rows: list[HistoryRow] = []
    for s in sessions:
        result = _analysis_from_job(s)
        date_str = s.created_at[:10]  # ISO date portion
        rows.append({
            "date": date_str,
            "label": s.label or s.filename or "—",
            "pitch_median": result.pitch.median,
            "formant_dispersion_hz": result.formants.formant_dispersion_hz,
            "spectral_tilt": result.spectral_tilt,
            "hnr": result.harmonicity.mean_hnr_db,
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
    storage = JobStore()

    if session_ids and len(session_ids) >= 2:
        # Compare by ID
        session_a = _get_session(storage, session_ids[0])
        session_b = _get_session(storage, session_ids[1])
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
        sessions = _list_sessions(storage, limit=last)
        if len(sessions) < 2:
            console.print(
                "[dim]Need at least 2 sessions to compare. "
                "Run 'vocal-analyzer analyze <file>' a few times first.[/dim]"
            )
            raise typer.Exit()
        # sessions are most-recent-first, compare oldest to newest
        session_a = sessions[-1]
        session_b = sessions[0]

    label_a = session_a.label or session_a.created_at[:10]
    label_b = session_b.label or session_b.created_at[:10]
    render_comparison(
        label_a,
        _analysis_from_job(session_a),
        label_b,
        _analysis_from_job(session_b),
    )
