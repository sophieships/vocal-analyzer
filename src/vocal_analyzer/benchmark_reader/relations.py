"""Check directional relations between grouped benchmark rows."""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Literal, cast

from vocal_analyzer.benchmark_reader.findings import is_stress_reference
from vocal_analyzer.benchmark_reader.metric_lookup import get_metric, has_metric
from vocal_analyzer.benchmark_reader.models import (
    BenchmarkResultRow,
    RelationFinding,
    RelationSkippedFinding,
    relation_finding,
    relation_skipped_finding,
)

logger = logging.getLogger(__name__)


def _pitch_variability_metric(row: BenchmarkResultRow) -> tuple[str, float]:
    """Use semitone variability when available, with Hz SD as legacy fallback."""
    if has_metric(row, "pitch.std_dev_semitones"):
        return "semitones", get_metric(row, "pitch.std_dev_semitones")
    return "Hz", get_metric(row, "pitch.std_dev")


def _pitch_variability_relation_finding(
    *,
    group: str,
    neutral: BenchmarkResultRow,
    comparison: BenchmarkResultRow,
    comparison_label: str,
    severity: Literal["fail", "warn"],
    message: str,
) -> RelationFinding | RelationSkippedFinding | None:
    comparison_unit, comparison_value = _pitch_variability_metric(comparison)
    neutral_unit, neutral_value = _pitch_variability_metric(neutral)
    if comparison_unit != neutral_unit:
        logger.warning(
            "Skipping %s pitch variability relation in %s because entries use "
            "mixed units (%s vs %s)",
            comparison_label,
            group,
            comparison_unit,
            neutral_unit,
        )
        return relation_skipped_finding(
            severity="warn",
            group=group,
            message=(
                "skipped "
                f"{comparison_label} vs neutral pitch variability check because entries use "
                f"mixed units ({comparison_unit} vs {neutral_unit})"
            ),
        )
    if comparison_value <= neutral_value:
        return relation_finding(severity=severity, group=group, message=message)
    return None


def _metric_relation_finding(
    *,
    group: str,
    higher: BenchmarkResultRow,
    lower: BenchmarkResultRow,
    metric_path: str,
    message: str,
    severity: Literal["fail", "warn"],
) -> RelationFinding | RelationSkippedFinding | None:
    if not has_metric(higher, metric_path) or not has_metric(lower, metric_path):
        return relation_skipped_finding(
            severity="warn",
            group=group,
            message=f"skipped {metric_path} relation because a metric is unavailable",
        )
    if get_metric(higher, metric_path) <= get_metric(lower, metric_path):
        return relation_finding(severity=severity, group=group, message=message)
    return None


def relation_checks(
    rows: list[BenchmarkResultRow],
) -> list[RelationFinding | RelationSkippedFinding]:
    """Evaluate grouped directional checks on one benchmark run."""
    grouped: dict[str, dict[str, list[BenchmarkResultRow]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        relation_group = cast(str | None, row["metadata"].get("relation_group"))
        relation_role = cast(str | None, row["metadata"].get("relation_role"))
        if relation_group and relation_role:
            grouped[relation_group][relation_role].append(row)

    findings: list[RelationFinding | RelationSkippedFinding] = []
    for group, items in grouped.items():
        if group.startswith("ravdess-"):
            neutral_list = items.get("neutral", [])
            neutral = neutral_list[0] if neutral_list else None
            happy_list = items.get("happy_high", []) or items.get("happy_low", [])
            happy_high = happy_list[0] if happy_list else None
            angry_list = items.get("angry_high", [])
            angry_high = angry_list[0] if angry_list else None
            if neutral and happy_high:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=happy_high,
                    comparison_label="happy_high",
                    severity="fail",
                    message="happy delivery should increase pitch variability over neutral",
                )
                if finding is not None:
                    findings.append(finding)
            if neutral and angry_high:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=angry_high,
                    comparison_label="angry_high",
                    severity="warn",
                    message="high-intensity angry delivery should increase pitch variability",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("emov-"):
            neutral_list = items.get("neutral", [])
            neutral = neutral_list[0] if neutral_list else None
            amused_list = items.get("amused", [])
            amused = amused_list[0] if amused_list else None
            anger_list = items.get("anger", [])
            anger = anger_list[0] if anger_list else None
            if neutral and amused:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=amused,
                    comparison_label="amused",
                    severity="warn",
                    message="amused delivery should usually raise pitch variability above neutral",
                )
                if finding is not None:
                    findings.append(finding)
            if neutral and anger:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=anger,
                    comparison_label="anger",
                    severity="warn",
                    message="anger should usually raise pitch variability above neutral",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("synthetic-vq-"):
            duplicate_roles = [
                role for role in ("clean", "breathy", "rough") if len(items.get(role, [])) > 1
            ]
            if duplicate_roles:
                findings.append(
                    relation_skipped_finding(
                        severity="warn",
                        group=group,
                        message=(
                            "skipped synthetic voice-quality relation because duplicate "
                            f"role rows were present: {', '.join(sorted(duplicate_roles))}"
                        ),
                    )
                )
                continue
            clean = items.get("clean", [None])[0]
            breathy = items.get("breathy", [None])[0]
            rough = items.get("rough", [None])[0]
            for comparison, label in ((breathy, "breathy"), (rough, "rough")):
                if clean is None or comparison is None:
                    continue
                for metric_path in (
                    "voice_quality.cpps_db",
                    "harmonicity.mean_hnr_db",
                ):
                    finding = _metric_relation_finding(
                        group=group,
                        higher=clean,
                        lower=comparison,
                        metric_path=metric_path,
                        severity="fail",
                        message=(
                            f"clean synthetic vowel should keep {metric_path} above "
                            f"{label} seeded-noise variant"
                        ),
                    )
                    if finding is not None:
                        findings.append(finding)
            if breathy is not None and rough is not None:
                finding = _metric_relation_finding(
                    group=group,
                    higher=breathy,
                    lower=rough,
                    metric_path="voice_quality.cpps_db",
                    severity="warn",
                    message="breathy synthetic vowel should keep CPPS above rough variant",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("cmu-"):
            all_rows = [row for role_rows in items.values() for row in role_rows]
            medians = [get_metric(row, "pitch.median") for row in all_rows]
            if medians and max(medians) - min(medians) > 35.0:
                findings.append(
                    relation_finding(
                        severity="warn",
                        group=group,
                        message="same-speaker neutral prompts drifted more than expected",
                    )
                )
        elif group == "thorsten-neutral-length":
            all_rows = [row for role_rows in items.values() for row in role_rows]
            pitch_classes = {row["classifications"]["pitch"] for row in all_rows}
            if len(pitch_classes) > 1:
                findings.append(
                    relation_finding(
                        severity="warn",
                        group=group,
                        message=(
                            "Thorsten neutral clips changed pitch classification across lengths"
                        ),
                    )
                )
        elif group.startswith("klattwerk-"):
            for higher_role, lower_role, metric in (
                ("i", "u", "formants.f2_median"),
                ("a", "i", "formants.f1_median"),
                ("a", "u", "formants.f1_median"),
            ):
                if higher_role not in items or lower_role not in items:
                    continue
                higher, lower = items[higher_role][0], items[lower_role][0]
                stress = any(is_stress_reference(row) for row in (higher, lower))
                finding = _metric_relation_finding(
                    higher=higher,
                    lower=lower,
                    metric_path=metric,
                    group=group,
                    message=f"/{higher_role}/ should keep higher {metric} than /{lower_role}/",
                    severity="warn" if stress else "fail",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("sustained-vowel-"):
            a_row = items.get("a", [None])[0]
            e_row = items.get("e", [None])[0]
            i_row = items.get("i", [None])[0]
            o_row = items.get("o", [None])[0]
            u_row = items.get("u", [None])[0]
            if (
                a_row
                and i_row
                and (
                    get_metric(a_row, "formants.f1_median")
                    <= get_metric(i_row, "formants.f1_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="sustained /a/ should keep a higher F1 than sustained /i/",
                    )
                )
            if (
                a_row
                and u_row
                and (
                    get_metric(a_row, "formants.f1_median")
                    <= get_metric(u_row, "formants.f1_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="sustained /a/ should keep a higher F1 than sustained /u/",
                    )
                )
            if (
                i_row
                and o_row
                and (
                    get_metric(i_row, "formants.f2_median")
                    <= get_metric(o_row, "formants.f2_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="front vowel /i/ should keep a higher F2 than back vowel /o/",
                    )
                )
            if (
                e_row
                and u_row
                and (
                    get_metric(e_row, "formants.f2_median")
                    <= get_metric(u_row, "formants.f2_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="front vowel /e/ should keep a higher F2 than back vowel /u/",
                    )
                )

    return findings
