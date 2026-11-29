"""The 'analyze' CLI command."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console, render_analysis, render_markdown
from vocal_analyzer.cli.presentation import load_preference_overrides, load_presentation_profile

# Only the light, always-needed names are imported at module scope: the typer
# option literals (typer resolves these annotations at registration) and the
# profile helpers used in the option defaults. The acoustics stack
# (engine.analyzer/audio, summaries.interpreter, html_report) is imported lazily
# inside ``analyze`` so importing this module — and the whole CLI app — does not
# drag parselmouth. See engine/analysis_types.py and tests/test_cli/test_import_hygiene.py.
from vocal_analyzer.engine.analysis_types import (
    FormantAnalysisMode,
    SibilantAnalysisMethod,
    SpeakerSimilarityMethod,
)
from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.goal_settlement import settle_unchosen_goal_profile
from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    get_profile,
    resolve_effective_profile,
    validate_profile_key,
)
from vocal_analyzer.summaries.metric_registry import build_metric_displays


def _derive_md_path(audio_file: Path) -> Path:
    """Derive a markdown output path from the audio file path."""
    return audio_file.with_name(audio_file.stem + "_analysis.md")


def _derive_html_path(audio_file: Path) -> Path:
    """Derive an HTML output path from the audio file path."""
    return audio_file.with_name(audio_file.stem + "_analysis.html")


def analyze(
    audio_file: Annotated[
        Path,
        typer.Argument(help="Path to a WAV or MP3 audio file to analyze."),
    ],
    label: Annotated[
        str | None,
        typer.Option("--label", "-l", help="Label for this session (e.g. 'week 3 practice')."),
    ] = None,
    pitch_floor: Annotated[
        float | None,
        typer.Option(
            help="Pitch floor in Hz for F0 detection. Defaults to the saved analysis default."
        ),
    ] = None,
    pitch_ceiling: Annotated[
        float | None,
        typer.Option(
            help="Pitch ceiling in Hz for F0 detection. Defaults to the saved analysis default."
        ),
    ] = None,
    max_formant: Annotated[
        float | None,
        typer.Option(
            help=(
                "Optional maximum formant frequency in Hz. "
                "Leave unset to automatically select an optimal ceiling via corridor search."
            )
        ),
    ] = None,
    formant_mode: Annotated[
        FormantAnalysisMode | None,
        typer.Option(
            "--formant-mode",
            help=(
                "Formant analysis mode: whole, per_vowel, or both. "
                "Defaults to the saved analysis default."
            ),
        ),
    ] = None,
    no_save: Annotated[
        bool,
        typer.Option("--no-save", help="Don't save this analysis to history."),
    ] = False,
    no_save_audio: Annotated[
        bool,
        typer.Option("--no-save-audio", help="Save results without retaining the recording."),
    ] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: rich, json, md, or html."),
    ] = "rich",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file path for md or html format."),
    ] = None,
    show_provenance: Annotated[
        bool,
        typer.Option(
            "--provenance",
            help=(
                "Also print the provenance block (input hash, settings, profile, "
                "app revision) as JSON. --format json always includes it."
            ),
        ),
    ] = False,
    no_preprocess: Annotated[
        bool,
        typer.Option(
            "--no-preprocess",
            help="Skip downsampling to 16 kHz; analyze at native sample rate.",
        ),
    ] = False,
    goal_profile: Annotated[
        str | None,
        typer.Option(
            "--goal-profile",
            help=(
                "Voice goal profile to overlay. One of: "
                f"{', '.join(sorted(BUILTIN_PROFILES))}. "
                "Defaults to the persisted UserConfig value, or "
                "custom_tracking_only (no reference bands) if no goal is chosen."
            ),
        ),
    ] = None,
    sibilant_method: Annotated[
        SibilantAnalysisMethod | None,
        typer.Option(
            "--sibilant-method",
            help=(
                "Sibilant analysis method: energy (heuristic), "
                "word_gated (runs the heuristic only inside transcript "
                "words whose orthography suggests /s/ or /z/; requires "
                "the transcribe extra), or off. Defaults to the saved "
                "analysis default."
            ),
        ),
    ] = None,
    speaker_reference: Annotated[
        str | None,
        typer.Option(
            "--speaker-reference",
            help=(
                "Name of an enrolled reference to compare against "
                "(see `vocal-analyzer list-references`). Adds speaker "
                "similarity: how alike the recording and the reference "
                "sound to a speaker-recognition model."
            ),
        ),
    ] = None,
    speaker_similarity_method: Annotated[
        SpeakerSimilarityMethod | None,
        typer.Option(
            "--speaker-similarity-method",
            help=(
                "Speaker-similarity method: cosine or off. Defaults to "
                "cosine when --speaker-reference is supplied, otherwise "
                "off."
            ),
        ),
    ] = None,
) -> None:
    """Analyze a voice recording and report descriptive acoustic cues."""
    # Deferred so importing this module (and cli.app) stays free of the
    # acoustics stack — see the module-scope import comment.
    from vocal_analyzer.cli.html_report import render_html
    from vocal_analyzer.engine.analyzer import AnalysisConfig
    from vocal_analyzer.engine.audio import (
        AudioLoadError,
        AudioTooShortError,
        UnusableAudioError,
    )
    from vocal_analyzer.engine.neural.manifest import compute_sha256
    from vocal_analyzer.installed_runtime import runtime_descriptor
    from vocal_analyzer.native_inference import analyze_file
    from vocal_analyzer.pipeline import ProvenanceInput, analysis_settings_payload, provenance_block
    from vocal_analyzer.summaries.interpreter import generate_summary

    if output is not None and output_format not in ("md", "html"):
        console.print("[red]Error:[/red] --output is only supported with --format md or html")
        raise typer.Exit(1)

    from vocal_analyzer.storage.jobs import JobStore

    user_config = settle_unchosen_goal_profile(lambda: JobStore().has_saved_session())
    if pitch_floor is None:
        pitch_floor = user_config.pitch_floor
    if pitch_ceiling is None:
        pitch_ceiling = user_config.pitch_ceiling
    if formant_mode is None:
        formant_mode = user_config.formant_mode
    # Names where word_gated came from, for the missing-transcription errors.
    sibilant_source = "--sibilant-method word_gated"
    if sibilant_method is None:
        sibilant_method = user_config.sibilant_method
        sibilant_source = "The saved sibilant_method default (word_gated)"
    resolved_profile = goal_profile if goal_profile is not None else user_config.goal_profile
    try:
        validate_profile_key(resolved_profile)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    if speaker_similarity_method is None:
        resolved_similarity_method: SpeakerSimilarityMethod = (
            "cosine" if speaker_reference is not None else "off"
        )
    else:
        resolved_similarity_method = speaker_similarity_method

    try:
        config = AnalysisConfig(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            max_formant=max_formant,
            formant_mode=formant_mode,
            preprocess=not no_preprocess,
            goal_profile=resolved_profile,
            sibilant_method=sibilant_method,
            speaker_similarity_method=resolved_similarity_method,
            speaker_reference_name=speaker_reference,
        )
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from None

    try:
        if sibilant_method == "word_gated":
            # Transcribe first so the analyzer's word_gated path has
            # segments to gate on. A missing transcribe extra fails fast
            # here with a clear install hint rather than silently
            # degrading to the energy path.
            try:
                from vocal_analyzer.engine.transcription import (
                    WhisperNotAvailableError,
                    transcribe_audio,
                )
            except ImportError as exc:
                console.print(
                    f"[red]Error:[/red] {sibilant_source} requires the "
                    f"transcribe extra. {TRANSCRIPTION_INSTALL_HINT}"
                )
                raise typer.Exit(1) from exc
            try:
                transcript = transcribe_audio(
                    audio_file,
                    model_name=user_config.whisper_model,
                    backend=user_config.whisper_backend,
                )
            except WhisperNotAvailableError as exc:
                console.print(
                    f"[red]Error:[/red] {sibilant_source} requires "
                    f"faster-whisper. {TRANSCRIPTION_INSTALL_HINT}"
                )
                raise typer.Exit(1) from exc
            except Exception as exc:  # noqa: BLE001 - report failures from any Whisper backend
                console.print(f"[red]Error:[/red] Transcription failed: {exc}")
                raise typer.Exit(1) from None
            result = analyze_file(audio_file, config, transcript_segments=transcript.segments)
        else:
            result = analyze_file(audio_file, config)
    except AudioLoadError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None
    except AudioTooShortError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None
    except UnusableAudioError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    # Mirror the web path (web/results_view): render every metric value,
    # but drop the reference-band (gender-coding) classification when the
    # shared show_classification toggle is off. resolve_effective_profile
    # with show_classification=False empties classify_metrics, so the
    # display builders below render value-only rows and neutral bands.
    overrides = load_preference_overrides()
    display_profile = load_presentation_profile(
        resolved_profile, config=user_config, overrides=overrides
    )
    # ADR 0004: the JSON output and the saved session carry the same report.
    report = {
        "analysis": result.to_dict(),
        "provenance": provenance_block(
            result,
            analysis_settings=analysis_settings_payload(
                config, model=user_config.whisper_model, backend=user_config.whisper_backend
            ),
            # As on the web, the stamp keeps the classification; the toggle
            # applies only to what the command renders.
            profile=resolve_effective_profile(get_profile(resolved_profile), overrides),
            provenance=ProvenanceInput(
                runtime=runtime_descriptor(),
                input_sha256=compute_sha256(audio_file),
                profile_overrides=overrides,
            ),
        ),
    }

    if output_format == "json":
        console.print_json(json.dumps(report, indent=2))
    else:
        metrics = build_metric_displays(result, goal_profile=display_profile)
        summary = generate_summary(result, profile=display_profile)
        if output_format == "md":
            md_content = render_markdown(result, summary, label=label, metrics=metrics)
            out_path = output or _derive_md_path(audio_file)
            out_path.write_text(md_content, encoding="utf-8")
            # soft_wrap: never hard-wrap the path mid-token — a wrapped path is
            # not copy-pasteable, and the injected newline is terminal-width- and
            # tmp-path-length-dependent, which makes output assertions flaky on CI.
            console.print(f"[green]Analysis saved to:[/green] {out_path}", soft_wrap=True)
        elif output_format == "html":
            html_content = render_html(result, summary, label=label, metrics=metrics)
            out_path = output or _derive_html_path(audio_file)
            out_path.write_text(html_content, encoding="utf-8")
            # soft_wrap: see the Markdown branch above — keep the saved path on one
            # logical line so it stays copy-pasteable and assertions stay stable.
            console.print(f"[green]HTML report saved to:[/green] {out_path}", soft_wrap=True)
        else:
            render_analysis(result, summary, metrics=metrics)
        if show_provenance:
            console.print_json(json.dumps(report["provenance"], indent=2))
        if goal_profile is None and not user_config.goal_profile_chosen:
            console.print(
                "[dim]No goal chosen, so no reference bands are shown. Choose one with "
                "`vocal-analyzer config set goal-profile <profile>`.[/dim]",
                soft_wrap=True,
            )

    # Save to history unless --no-save
    if not no_save:
        # Import outside the try/except below: the except tuple references
        # sqlite3.DatabaseError and JobSchemaError, so importing them inside
        # the try would let an ImportError raise NameError while evaluating
        # the tuple and mask the real failure.
        import sqlite3

        from vocal_analyzer.storage.job_rows import Job
        from vocal_analyzer.storage.job_rows import UnsupportedSchemaVersionError as JobSchemaError
        from vocal_analyzer.storage.jobs import JobStore

        try:
            storage = JobStore()
            filename = Path(result.audio_info.file_path).name
            session = Job.new(
                input={},
                audio_path=None,
                filename=filename,
                label=label or filename,
            ).with_updates(
                status="done",
                phase="done",
                message="Complete",
                result=report,
            )
            storage.create(session)
            if not no_save_audio:
                try:
                    audio_path = storage.artifact_path(session.id, filename)
                    shutil.copyfile(audio_file, audio_path)
                    storage.update(session.id, audio_path=storage.stored_audio_path(audio_path))
                except OSError:
                    storage.delete(session.id)
                    raise
            console.print(
                f"[dim]Session saved (id: {session.id[:8]}). "
                f"Run 'vocal-analyzer history' to view past sessions.[/dim]"
            )
        except (OSError, json.JSONDecodeError, sqlite3.DatabaseError, JobSchemaError) as e:
            console.print(f"[yellow]Warning:[/yellow] Failed to save session: {e}")
