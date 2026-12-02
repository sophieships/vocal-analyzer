"""History and compare CLI commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.comparison import render_comparison
from vocal_analyzer.cli.display import HistoryRow, console, render_history
from vocal_analyzer.cli.presentation import load_presentation_profile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.job_rows import Job, JobReadError, UnsupportedSchemaVersionError
from vocal_analyzer.storage.jobs import JobStore


def _analysis_from_job(job: Job) -> AnalysisResult:
    if not job.result or "analysis" not in job.result:
        raise ValueError(f"Session {job.id} has no analysis result.")
    return AnalysisResult.from_dict(job.result["analysis"])


def _safe_analysis_from_job(job: Job) -> AnalysisResult | None:
    """Parse a job's analysis, warning and returning None on a corrupt payload.

    One corrupt saved session must not crash the whole ``history``/``compare``
    listing. This guard covers the payload level: a blob that reads fine but
    whose analysis dict is structurally malformed (``AnalysisResult.from_dict``
    raises KeyError/ValueError/TypeError). Storage-level failures — truncated
    JSON, schema drift — raise inside ``store.list`` before any row reaches
    this function, so ``_list_sessions`` passes ``skip_read_errors=True`` to
    skip those. Together the two layers keep the scanning paths total; the
    skipped row is named on stderr here (the storage layer logs its own).
    """
    try:
        return _analysis_from_job(job)
    except (KeyError, ValueError, TypeError) as exc:
        typer.echo(
            f"Warning: skipping unreadable session {job.id} ({exc}).",
            err=True,
        )
        return None


def _list_sessions(store: JobStore, *, limit: int) -> list[Job]:
    # skip_read_errors: a blob that fails at the storage layer (truncated
    # JSON -> JobReadError, schema drift -> UnsupportedSchemaVersionError)
    # raises inside store.list, before _safe_analysis_from_job ever sees the
    # row. Skipping keeps one unreadable session from crashing the whole
    # listing, consistent with the payload-level guard.
    jobs, _ = store.list(
        kind="analyze",
        status="done",
        label_set=True,
        limit=limit,
        skip_read_errors=True,
    )
    return jobs


def _get_session(store: JobStore, session_id: str) -> Job | None:
    """Resolve an exact or prefix session id.

    Raises ``JobReadError``/``UnsupportedSchemaVersionError`` when the named
    session exists but its blob is unreadable — the caller explicitly asked
    for that session, so it must surface an error rather than skip. The
    prefix scan skips unrelated unreadable rows.
    """
    if job := store.get(session_id):
        return job
    jobs, _ = store.list(
        kind="analyze", status="done", label_set=True, limit=10_000, skip_read_errors=True
    )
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
        console.print("[dim]No sessions yet. Run 'vocal-analyzer analyze <file>' first.[/dim]")
        raise typer.Exit()

    rows: list[HistoryRow] = []
    for s in sessions:
        result = _safe_analysis_from_job(s)
        if result is None:
            continue
        date_str = s.created_at[:10]  # ISO date portion
        rows.append(
            {
                "date": date_str,
                "label": s.label or s.filename or "—",
                "analysis_method_version": result.analysis_method_version,
                "pitch_median": result.pitch.median,
                "formant_dispersion_hz": result.formants.formant_dispersion_hz,
                "spectral_tilt": result.spectral_tilt,
                "hnr": result.harmonicity.mean_hnr_db,
            }
        )

    if not rows:
        console.print("[dim]No readable sessions to show.[/dim]")
        raise typer.Exit()

    render_history(rows, goal_profile=load_presentation_profile())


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
        # Each argument is a session ID *or* a file path (per the help
        # text). Resolve each: try it as a session first, then fall back to
        # analyzing it as an audio file on disk, and only error if neither.
        # Both resolution steps can fail on malformed input — a resolved
        # session with no stored analysis result, or an unusable audio file —
        # so mirror the ``analyze`` command's clean handling (red one-line
        # message + exit 1) instead of letting a raw traceback escape.
        from vocal_analyzer.engine.audio import (
            AudioLoadError,
            AudioTooShortError,
            UnusableAudioError,
        )
        from vocal_analyzer.native_inference import analyze_file

        resolved: list[tuple[str, AnalysisResult]] = []
        for arg in session_ids[:2]:
            # The user named this session explicitly, so an unreadable blob
            # must error cleanly (not skip): storage-level read failures
            # surface from _get_session, payload-level parse failures from
            # _analysis_from_job — the same modes _safe_analysis_from_job
            # skips over on the scanning paths.
            try:
                session = _get_session(storage, arg)
            except (JobReadError, UnsupportedSchemaVersionError) as exc:
                console.print(f"[red]Error:[/red] session {arg} is unreadable: {exc}")
                raise typer.Exit(1) from None
            if session is not None:
                label = session.label or session.created_at[:10]
                try:
                    analysis = _analysis_from_job(session)
                except (KeyError, ValueError, TypeError) as exc:
                    console.print(f"[red]Error:[/red] session {arg} is unreadable: {exc}")
                    raise typer.Exit(1) from None
                resolved.append((label, analysis))
                continue
            path = Path(arg)
            if path.exists():
                try:
                    analysis = analyze_file(path)
                except (AudioLoadError, AudioTooShortError, UnusableAudioError) as exc:
                    console.print(f"[red]Error:[/red] {exc}")
                    raise typer.Exit(1) from None
                resolved.append((arg, analysis))
                continue
            console.print(f"[red]Not found:[/red] {arg} (not a session ID or file path)")
            raise typer.Exit(1)

        (label_a, result_a), (label_b, result_b) = resolved
        render_comparison(
            label_a, result_a, label_b, result_b, goal_profile=load_presentation_profile()
        )
        return

    # Compare last N sessions. Parse each defensively so one corrupt saved
    # blob can't crash the comparison — skip it (with a stderr warning) and
    # compare the readable ones, most-recent-first order preserved.
    sessions = _list_sessions(storage, limit=last)
    readable = [
        (session.label or session.created_at[:10], parsed)
        for session in sessions
        if (parsed := _safe_analysis_from_job(session)) is not None
    ]
    if len(readable) < 2:
        console.print(
            "[dim]Need at least 2 readable sessions to compare. "
            "Run 'vocal-analyzer analyze <file>' a few times first.[/dim]"
        )
        raise typer.Exit()
    # readable is most-recent-first, compare oldest to newest
    label_a, result_a = readable[-1]
    label_b, result_b = readable[0]
    render_comparison(
        label_a, result_a, label_b, result_b, goal_profile=load_presentation_profile()
    )
