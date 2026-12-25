import { vowelBaseline, type ReadingContext } from './vowel-baseline';
import type { VocalCore } from '../../vocal-core/vocal-core';
import { MAX_CREDIBLE_VTL_CM, VTL_CONSISTENCY_TOLERANCE_CM } from './acoustics.generated';
import { tractLengthCm } from './tract-length';
import catalog from './catalog.json';
import { ApplicationError, type AnalysisReport, type Contracts } from './contracts';
import type { MetricDisplay, PerVowelFormantAnalysis } from './generated';
import { profileTargets, resolveProfile } from './targets';
import { isRecord } from './is-record';

const labels: Record<string, string> = catalog.short_labels;
const tooltips: Record<string, string> = catalog.tooltips;
const tiers: Record<string, { label: string; description: string }> = catalog.evidence.tiers;
const tierByKey = new Map(catalog.evidence.metrics.map(({ key, tier }) => [key, tier]));
const fields = new Map(catalog.catalog.fields.map((field) => [field.key, field]));

function positive(value?: number | null) {
  return value != null && value > 0 ? value : null;
}

// Older reports stored the aggregate at the top level. Like FormantResult.from_dict,
// discard the section if the stored dispersion and tract length disagree.
function displayFormants(
  formants: AnalysisReport['analysis']['formants'] & Partial<PerVowelFormantAnalysis>
) {
  const modes = formants.available_modes;
  const flat = formants.f1_median != null && formants.f2_median != null;
  const whole =
    formants.whole_recording ??
    (flat &&
    'f3_median' in formants &&
    formants.num_voiced_frames != null &&
    (!modes?.length || modes.includes('whole_recording'))
      ? formants
      : null);
  const dispersion = positive(whole?.formant_dispersion_hz);
  const length = positive(whole?.vtl_cm);
  if (
    (dispersion == null) !== (length == null) ||
    (length != null &&
      dispersion != null &&
      (length > MAX_CREDIBLE_VTL_CM ||
        Math.abs(length - tractLengthCm(dispersion)) > VTL_CONSISTENCY_TOLERANCE_CM))
  )
    return {};
  const per =
    formants.per_vowel ??
    (flat && (formants.vowel_segments?.length || formants.vowel_summaries?.length)
      ? formants
      : null);
  return {
    whole_recording: whole && {
      f1_median: whole.f1_median,
      f2_median: whole.f2_median,
      f3_median: whole.f3_median,
      num_voiced_frames: whole.num_voiced_frames,
      f4_median: positive(whole.f4_median),
      formant_ceiling_hz: positive(whole.formant_ceiling_hz),
      formant_dispersion_hz: dispersion,
      vtl_cm: length,
    },
    per_vowel:
      per &&
      (per.evidence ?? {
        segment_count: per.vowel_segments?.length ?? 0,
        vowel_class_count: per.vowel_summaries?.length ?? 0,
        legacy: true,
      }),
  };
}

function displayInput(analysis: AnalysisReport['analysis']) {
  const { spectral_tilt, pitch } = analysis;
  const input: Record<string, Record<string, unknown>> = {};
  for (const [key, names] of Object.entries(catalog.display_fields)) {
    const block = analysis[key as keyof typeof catalog.display_fields];
    if (block)
      input[key] = Object.fromEntries(Object.entries(block).filter(([k]) => names.includes(k)));
  }
  const quality = input.voice_quality;
  const preferred = analysis.voice_quality?.preferred_metric;
  if (preferred && quality[`${preferred}_db`] == null) quality.preferred_metric = null;
  // Raw H1-H2 was stored as spectral_tilt before the voice quality block existed.
  if (
    spectral_tilt != null &&
    quality?.raw_h1_h2_db == null &&
    !quality?.raw_h1_h2_suppressed_at_high_f0
  ) {
    input.voice_quality = {
      ...quality,
      raw_h1_h2_db: spectral_tilt,
      preferred_metric: quality?.preferred_metric ?? 'raw_h1_h2',
      raw_h1_h2_suppressed_at_high_f0: !quality && pitch.median > catalog.display.high_f0,
    };
  }
  return {
    ...input,
    analysis_method_version: analysis.analysis_method_version,
    measurement_warnings: analysis.measurement_warnings,
    metric_evidence: analysis.metric_evidence,
    ...displayFormants(analysis.formants),
  };
}

type Presented = Required<
  Pick<AnalysisReport, 'metrics' | 'method_versions' | 'summary' | 'resonance_f1_f3'>
>;

/** The parts of the core's presentation that this module and the report's readers use. */
function isPresented(value: unknown): value is Presented {
  return (
    isRecord(value) &&
    Array.isArray(value.metrics) &&
    value.metrics.every(
      (row: unknown) =>
        isRecord(row) &&
        typeof row.key === 'string' &&
        typeof row.label === 'string' &&
        (row.value == null || (Number.isFinite(row.value) && isRecord(row.extras)))
    ) &&
    isRecord(value.method_versions) &&
    typeof value.summary === 'string' &&
    isRecord(value.resonance_f1_f3) &&
    isRecord(value.resonance_f1_f3.summary) &&
    Array.isArray(value.resonance_f1_f3.series)
  );
}

function decorate(rows: MetricDisplay[]) {
  const counts: Record<string, number> = Object.fromEntries(
    Object.keys(tiers).map((key) => [key, 0])
  );
  const metrics = [];
  for (const row of rows) {
    const field = fields.get(row.key);
    row.short_label = labels[row.key] ?? row.label;
    row.family = (field?.family ?? 'Other') as MetricDisplay['family'];
    row.is_family_default = field?.is_family_default ?? false;
    row.tooltip = row.tooltip ? tooltips[row.tooltip] : '';
    if (row.value == null) continue;
    const extras = row.extras!;
    const model = extras.model_evidence_status;
    const tier =
      model === 'experimental'
        ? model
        : model === 'descriptive'
          ? 'descriptive only'
          : tierByKey.get(row.key);
    if (!tier) continue;
    const status = { tier, ...tiers[tier] };
    counts[tier]++;
    extras.evidence_status = status;
    metrics.push({ key: row.key, ...status });
  }
  return { ...catalog.evidence, counts, metrics };
}

/** A saved reading needs only the shell's core and current preferences (ADR 0010). */
export function presentReport(
  report: AnalysisReport,
  config: Pick<Contracts['AppConfig'], 'goal_profile' | 'goal_set_at'>,
  preferences: Pick<Contracts['Preferences'], 'target_overrides'>,
  core: VocalCore,
  context?: ReadingContext
): AnalysisReport {
  const profile = resolveProfile(config, preferences, core);
  const request = {
    action: 'report',
    analysis: displayInput(report.analysis),
    tracks: report.timeline?.formant_tracks,
    catalog: catalog.display,
    paths: catalog.headline_paths,
    profile,
  };
  const payload = JSON.stringify(request, (_, value: unknown) =>
    typeof value === 'string' ? value.replace(/[\ud800-\udfff]/gu, '\ufffd') : value
  );
  const result: unknown = JSON.parse(core.presentationJson(payload));
  if (!isPresented(result))
    throw new ApplicationError('CONTRACT_INVALID', 'Invalid report presentation.');
  return {
    ...report,
    ...result,
    ...(context &&
      report.reading_vowels && {
        vowel_baseline: vowelBaseline(
          report.reading_vowels,
          context,
          config.goal_profile,
          config.goal_set_at
        ),
      }),
    evidence_status: decorate(result.metrics),
    ...profileTargets(profile),
    band_edge_tolerances: { ...catalog.band_edge_tolerances },
    presented_profile: { key: profile.key, display_name: profile.display_name },
  };
}
