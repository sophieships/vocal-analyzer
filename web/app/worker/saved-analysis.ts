import type { VocalCore } from '../../vocal-core/vocal-core';
import { VOCAL_CORE_MODULE } from '../../vocal-core/module-pin';
import { saved, config as defaults } from '../application/catalog.json';
import {
  ApplicationError,
  type AnalysisReport,
  type AnalysisSettings,
} from '../application/contracts';
import { presentReport } from '../application/presentation';
import { resolveProfile } from '../application/targets';
import { isRecord } from '../application/is-record';
import { acoustics, type Request } from './saved-acoustics';
import { charts, words } from './saved-report';
import { tracks, type Tracks } from './saved-tracks';

function settings({ settings: s, config }: Request) {
  return {
    ...defaults.analysis_settings,
    ...Object.fromEntries(
      Object.entries(s).filter(([k, v]) => v != null && k !== 'setup_fingerprint')
    ),
    formant_mode: s.passage_text ? 'both' : (s.formant_mode ?? 'both'),
    goal_profile: s.goal_profile ?? config.goal_profile,
    speaker_similarity_method:
      s.speaker_similarity_method ?? (s.speaker_reference ? 'cosine' : 'off'),
    model: s.model ?? config.whisper_model,
    backend: s.backend ?? config.whisper_backend,
    alignment_backend: s.passage_text ? 'ctc_wav2vec2' : (s.alignment_backend ?? 'transcript'),
    alignment_language: s.alignment_language || 'en',
  } as AnalysisSettings;
}

// Store track bits directly. The durable recording supplies PCM on retry.
function encode({ times, f0, rows, ...metadata }: Tracks) {
  const header = new TextEncoder().encode(JSON.stringify({ ...metadata, count: times.length }));
  const size = new Uint32Array([header.length]);
  // Blob snapshots the views. The second stage still reads the original tracks.
  return new Blob([size, header, times, f0, rows as BlobPart]);
}

// Only what the second stage cannot do without. Other numbers may be null (NaN) or absent (undefined).
function isHeader(
  value: unknown
): value is Omit<Tracks, 'rows' | 'times' | 'f0'> & { count: number } {
  return (
    isRecord(value) &&
    Number.isInteger(value.count) &&
    isRecord(value.pitch) &&
    Number.isFinite(value.pitch.median) &&
    Number.isFinite(value.pitch.effective_floor_hz) &&
    isRecord(value.formants) &&
    Array.isArray(value.formants.available_modes)
  );
}

// The checkpoint only saves time, so an unreadable one means measuring the recording again.
async function restore(blob: Blob, rate: number): Promise<Tracks | null> {
  try {
    const length = new Uint32Array(await blob.slice(0, 4).arrayBuffer())[0];
    if (!(4 + length <= blob.size)) return null;
    const header: unknown = JSON.parse(await blob.slice(4, 4 + length).text());
    if (!isHeader(header)) return null;
    const { count, ...metadata } = header;
    const data = new Float64Array(await blob.slice(4 + length).arrayBuffer());
    // Every recording with tracks has a voiced frame, and formant rows of 11 values from 16 kHz up.
    const rows = data.length - 2 * count;
    if (count < 1 || rows < 0 || rows % 11 || rows > 0 !== rate >= 16000) return null;
    return {
      ...metadata,
      times: data.subarray(0, count),
      f0: data.subarray(count, 2 * count),
      rows: data.subarray(2 * count),
    };
  } catch {
    return null;
  }
}

export async function savedAnalysis(
  req: Request,
  pcm: { samples: Float32Array; sampleRate: number },
  newCore: () => Promise<VocalCore>,
  progress: (msg: string) => void,
  checkpoint?: Blob,
  persist?: (blob: Blob) => Promise<void>
) {
  const s = settings(req);
  const { samples, sampleRate } = pcm;
  let first: VocalCore | undefined = await newCore();
  if (samples.length && samples.length < sampleRate) {
    const shown = Math.floor((samples.length / sampleRate) * 10) / 10;
    throw new ApplicationError(
      'INVALID_AUDIO',
      `Recording is ${shown.toFixed(1)}s — too short to analyze. Minimum is 1.0s.`
    );
  }
  const filtered = first.preprocessSavedAudio(samples, sampleRate, !!s.preprocess);
  const rate = filtered.length ? 16000 : sampleRate;
  const x = filtered.length ? filtered : Float64Array.from(samples);
  const restored = checkpoint && (await restore(checkpoint, rate));
  progress(restored ? 'Restoring pitch and formants' : 'Measuring pitch');
  const batch = { x, rate, source: samples, sourceRate: sampleRate, s, progress };
  const t = restored || tracks(first, batch);
  const heap = first.memoryBytes();
  first = undefined;
  if (!restored && persist) await persist(encode(t));
  const core = await newCore();
  const { analysis, timeline, analysis_method_version, voiced } = acoustics(core, t, batch, req);
  const {
    preferences,
    editedTranscript: edit,
    provenance: { rerun_of, runtime, ...hashes },
  } = req;
  const { layers, ...text } = words(core, edit, s, t, voiced, timeline.duration);
  const config = { ...req.config, goal_profile: s.goal_profile! };
  const { key, target_bands, target_directions } = resolveProfile(config, preferences, core);
  const overrides = Object.fromEntries(
    Object.entries(preferences.target_overrides ?? {}).map(([k, v]) => [
      k,
      { low: v.low ?? null, high: v.high ?? null },
    ])
  );
  const provenance = {
    ...hashes,
    ...(rerun_of && { rerun_of }),
    runtime: {
      ...runtime,
      application_sha256: runtime.runtime_manifest_sha256,
      runtime_manifest_sha256: VOCAL_CORE_MODULE.sha256,
    },
    analysis_settings: s,
    method_versions: { ...analysis_method_version, ...(edit && { transcript_edit: saved.edit }) },
    profile: {
      key,
      target_bands: Object.fromEntries(
        Object.entries(target_bands).flatMap(([k, v]) =>
          v ? [[k, { low: v.low, high: v.high }]] : []
        )
      ),
      target_directions,
      overrides,
    },
    ...(edit && {
      transcript_source: 'edited' as const,
      edited_word_count: edit.words.filter((w) => w.changed).length,
    }),
  };
  const report: AnalysisReport = {
    analysis,
    analysis_settings: s,
    timeline: { ...timeline, ...layers },
    ...text,
    provenance,
    metric_evidence: analysis.metric_evidence,
    ranges: saved.ranges,
    ...charts(analysis.formants.per_vowel),
  };
  if (s.passage_text)
    report.reading_vowels = {
      goal_profile: key,
      vowels: {},
      token_count: 0,
      passage_id: s.passage_id ?? null,
      max_formant_hz: s.max_formant_hz ?? null,
      optimize_formant_ceiling: !!s.optimize_formant_ceiling,
      formant_mode: 'both',
      method_versions: {
        formants: analysis_method_version['formants.per_vowel.formant_ceiling_hz'],
        reading_vowels: '2',
        ctc_wav2vec2: '2',
      },
    };
  const presented = presentReport(report, config, preferences, core);
  delete presented.presented_profile;
  return { report: presented, heapBytes: Math.max(heap, core.memoryBytes()) };
}
