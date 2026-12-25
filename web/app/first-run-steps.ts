// First run's four steps (SETTINGS.md "First run"): each gives its heading and
// its content, and first-run.ts draws the top bar, the step progress and the footer around them.
import type { Contracts } from './application/contracts';
import { SAMPLE_ROUTE } from './adapters/sample-recording';
import { privacyFacts } from './audio-privacy';
import { bandReading } from './band-status';
import { bandScale } from './components/band-scale';
import { factList } from './components/fact-list';
import { radioGroup } from './components/radio-option';
import { readMoreLink } from './components/read-more';
import { startChoice } from './components/start-choice';
import type { Range } from './components/status-pill';
import { METRICS } from './settings-metrics';
import { el } from './shared/dom-helpers';

/** A profile with the pitch band it would have in effect; `customPitch` when that is a saved custom band. */
export type SetupProfile = Contracts['Profiles']['profiles'][number] & { customPitch?: boolean };

export interface StepContext {
  profiles: SetupProfile[];
  /** The chosen profile's key, or '' while nothing is chosen. */
  choice: string;
  choose(this: void, key: string): void;
  /** Leaves first run for Practice, ready and not recording, for Recordings' upload picker or for the sample's reading. */
  start(route: 'practice' | 'recordings' | typeof SAMPLE_ROUTE): void;
}

export interface Step {
  heading: string;
  body: Node[];
}

/** How far under the band step 2's second recording sits. */
const UNDER_BY_HZ = 15;
/** Step 2's recording for tracking only, which has no band to place it against. */
const TRACKING_EXAMPLE_HZ = 180;

const chosenProfile = (ctx: StepContext) =>
  ctx.profiles.find((profile) => profile.key === ctx.choice);
const chosenBand = (ctx: StepContext): Range | null =>
  chosenProfile(ctx)?.target_bands.pitch ?? null;

/** A profile as a radio option: its name, and its pitch band to start, the custom one that stays, or that it has none. */
function profileOption(profile: SetupProfile) {
  const pitch = profile.target_bands.pitch;
  return {
    value: profile.key,
    label: profile.display_name,
    caption: !pitch
      ? 'No bands, just your numbers over time.'
      : profile.customPitch
        ? `Your custom pitch band, ${pitch.low}–${pitch.high} Hz, stays.`
        : `Pitch band ${pitch.low}–${pitch.high} Hz to start.`,
  };
}

export function chooseStep(ctx: StepContext): Step {
  return {
    heading: 'Choose a starting point',
    body: [
      el('p', {
        class: 'va-body',
        text:
          'A profile sets your bands, the ranges you practice toward. A reference profile uses ranges ' +
          'from published voice research. It describes those ranges, not you, and you can change it any time.',
      }),
      el('div', {
        class: 'va-card va-first-run__choices',
        children: [
          radioGroup({
            label: 'Starting point',
            rows: true,
            value: ctx.choice,
            onChange: ctx.choose,
            options: ctx.profiles.map(profileOption),
          }),
        ],
      }),
    ],
  };
}

// A recording's pitch against the band, as a Standing band-scale with its caption under it.
function example(value: number, band: Range | null, caption: string): Node[] {
  return [
    bandScale({
      metric: 'pitch',
      size: 'standing',
      label: 'Pitch',
      value,
      band,
      unit: 'Hz',
      fallback: METRICS[0].scale,
      reading: bandReading('pitch', value, band, 'Hz', { noBand: 'No band' }),
    }),
    el('p', { class: 'va-caption', text: caption }),
  ];
}

/** Two recordings against the chosen profile's pitch band, or one rail and dot for tracking only. */
export function bandStep(ctx: StepContext): Step {
  const band = chosenBand(ctx);
  const examples = el('div', {
    class: 'va-first-run__examples',
    children: band
      ? [
          ...example(
            Math.round((band.low + band.high) / 2),
            band,
            'Inside your band: the band fills in.'
          ),
          ...example(
            band.low - UNDER_BY_HZ,
            band,
            `${UNDER_BY_HZ} Hz under your band: a line shows how far.`
          ),
        ]
      : example(TRACKING_EXAMPLE_HZ, null, 'No band: the dot shows where a recording sits.'),
  });
  if (!band) {
    return {
      heading: 'How your numbers read',
      body: [
        el('p', {
          class: 'va-body',
          text:
            'Every measurement sits on a scale. Tracking only draws no band, so each recording is a dot ' +
            'on the rail, and Progress shows how your numbers move over time.',
        }),
        examples,
      ],
    };
  }
  return {
    heading: 'How your band reads',
    body: [
      el('p', {
        class: 'va-body',
        text:
          'Pitch, resonance and expressiveness each sit on a scale with your band on it. Here are two ' +
          'example recordings against your pitch band.',
      }),
      examples,
    ],
  };
}

/** Where the voice stays in this build, and a link to the guide's privacy page. */
export function privacyStep(): Step {
  const { heading, facts } = privacyFacts();
  return {
    heading,
    body: [
      factList(facts, 'va-card va-first-run__facts'),
      readMoreLink('/docs/privacy', 'where your voice goes'),
    ],
  };
}

export function startStep(ctx: StepContext): Step {
  const live = chosenBand(ctx)
    ? 'Speak and watch your pitch move against your band.'
    : 'Speak and watch your pitch move as you go.';
  return {
    heading: 'Where would you like to start?',
    body: [
      startChoice({
        icon: 'mic',
        title: 'Practice live',
        onPress: () => ctx.start('practice'),
        caption:
          live +
          ' Uses your microphone; each take is kept in this browser until you save or discard it.',
      }),
      startChoice({
        icon: 'upload',
        title: 'Analyze a recording',
        onPress: () => ctx.start('recordings'),
        caption:
          'Read a short passage into any recorder app, then add the file. Recordings gives you the full reading.',
      }),
      startChoice({
        icon: 'chart-line',
        title: 'Open sample recording',
        onPress: () => ctx.start(SAMPLE_ROUTE),
        caption: 'See the full reading of three short sentences, with no microphone or file.',
      }),
    ],
  };
}
