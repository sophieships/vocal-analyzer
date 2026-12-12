import type { VocalCore } from '../../vocal-core/vocal-core';
import { saved } from '../application/catalog.json';
import type { AnalysisReport, AnalysisSettings } from '../application/contracts';
import type { FormantResult } from '../application/generated';
import { roundLikePython as round } from '../application/round';
import type { Request } from './saved-acoustics';
import { sample, empty, type Tracks } from './saved-tracks';

// Only catalog labels and measured numbers enter these serialized chart fields.
export function charts(per: FormantResult['per_vowel']) {
  const fixed = (v: number, d = 1) => round(v, d).toFixed(d);
  const dots = per?.vowel_segments?.map(({ f1, f2, vowel_class, stability_score: p }) => {
    const { color } = saved.vowels.find((v) => v.name === vowel_class)!;
    return `<circle cx="${fixed(45 + ((2800 - f2) / 2000) * 310)}" cy="${fixed(45 + ((f1 - 200) / 700) * 310)}" r="${fixed(2.5 + p * 2.5)}" fill="${color}" opacity="0.65"><title>${vowel_class}: F1=${fixed(f1, 0)} F2=${fixed(f2, 0)} (stability=${fixed(p, 2)})</title></circle>`;
  });
  const bars = per?.vowel_summaries?.map(({ f2_median: f, vowel_class }, i, all) => {
    const { color, label } = saved.vowels.find((v) => v.name === vowel_class)!;
    const group = 430 / all.length,
      w = Math.min(group * 0.6, 50),
      x = 50 + i * group + (group - w) / 2,
      y = 180 - ((f - 800) / 1600) * 160;
    const text = (at: number, size: number, fill: string, value: string) =>
      `<text x="${fixed(x + w / 2)}" y="${fixed(at)}" text-anchor="middle" font-size="${size}" fill="${fill}" font-family="Menlo,Consolas,monospace">${value}</text>`;
    return [
      `<rect x="${fixed(x)}" y="${fixed(y)}" width="${fixed(w)}" height="${fixed(180 - y)}" rx="3" fill="${color}" opacity="0.75"><title>${vowel_class}: F2=${fixed(f, 0)} Hz</title></rect>`,
      text(y - 5, 9, color, fixed(f, 0)),
      text(194, 8, '#8B8FA3', label.split('(')[0].trim()),
    ].join('\n');
  });
  return {
    vowel_space_svg: dots ? saved.space.replace('{dots}', dots.join('\n')) : null,
    vowel_bars_svg: bars ? saved.bars.replace('{bars}', bars.join('\n')) : null,
  };
}

export function words(
  core: VocalCore,
  edit: Request['editedTranscript'],
  s: AnalysisSettings,
  t: Tracks,
  voiced: Float64Array,
  duration: number
) {
  const segments =
    edit?.words.map(({ text, start, end, joins_previous }) => ({
      text,
      start,
      end,
      ...(joins_previous && { joins_previous }),
    })) ?? [];
  const word_segments = segments.map(({ text, start, end }) => ({ text, start, end }));
  const layers = { word_segments, phone_segments: [], vowel_segments: [] };
  const alignment = {
    ...saved.alignment[edit ? (s.alignment_backend === 'transcript' ? 1 : 2) : 0],
    ...layers,
    requested_backend: s.alignment_backend,
    language: s.alignment_language,
  } as AnalysisReport['alignment'];
  const non_speech_spans = [];
  if (edit)
    for (let i = 0; i < voiced.length; i++) {
      const start = voiced[i];
      while (voiced[i + 1] - voiced[i] <= 1) i++;
      const end = voiced[i];
      if (end - start >= 2 && !segments.some((w) => w.start <= end && w.end >= start))
        non_speech_spans.push({ start: round(start, 3), end: round(end, 3) });
    }
  const vowel_formants = segments.flatMap((segment) => {
    const a = Math.max(0, segment.start),
      b = Math.min(duration, segment.end);
    if (!t.rows.length || b <= a) return [];
    const values: number[] = [];
    let i = 0;
    for (let time = a; time <= b; time += 0.01) {
      while (voiced[i] < time - 0.020000001) i++;
      if (voiced[i] <= time + 0.020000001)
        values.push(...[1, 2, 3].map((k) => sample(t.rows, time, k)), NaN);
    }
    const data = core.savedMeasure(
      'medians',
      new Float64Array(values),
      empty,
      new Float64Array([t.formants.formant_ceiling_hz ?? Infinity])
    );
    const [f1_median, f2_median, f3_median] = Array.from(
      data.slice(0, 3),
      (v) => round(v, 1) || null
    );
    return [
      { segment, f1_median, f2_median, f3_median, num_frames: Math.max(...data.slice(4, 7)) },
    ];
  });
  const full_text = segments.map((w, i) => (i && !w.joins_previous ? ' ' : '') + w.text).join('');
  return {
    layers,
    alignment,
    transcript: edit
      ? {
          full_text,
          segments,
          model_name: 'edited',
          backend_name: null,
          vowel_formants,
          non_speech_spans,
        }
      : null,
    transcript_status: edit ? { state: 'available' as const, source: 'edited' as const } : null,
  };
}
