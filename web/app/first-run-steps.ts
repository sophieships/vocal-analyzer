// First run's four steps (SETTINGS.md "First run", #1083 items 2–5): each gives its heading and
// its content, and first-run.ts draws the top bar, the step progress and the footer around them.
import type { Contracts } from './application/contracts';
import { privacyFacts } from './audio-privacy';
import { bandReading } from './band-status';
import { bandScale } from './components/band-scale';
import { radioGroup } from './components/radio-option';
import { startChoice } from './components/start-choice';
import type { Range } from './components/status-pill';
import { switchControl } from './components/switch';
import { GENDER_CODING_CAPTION } from './gender-prefs';
import { referenceRanges } from './home/headline';
import { profileOption } from './settings-logic';
import { METRICS } from './settings-metrics';
import { el } from './shared/dom-helpers';

type Profile = Contracts['Profiles']['profiles'][number];

export interface StepContext {
  profiles: Profile[];
  /** The chosen profile's key, or '' while nothing is chosen. */
  choice: string;
  /** Gender coding, the default every page follows unless set on its own. */
  coding: boolean;
  choose(key: string): void;
  /** Saves gender coding; a rejection puts the switch back. */
  setCoding(on: boolean): Promise<void>;
  /** Leaves first run for Practice, ready and not recording, or for Studio's upload picker. */
  start(route: 'practice' | 'studio'): void;
}

export interface Step {
  heading: string;
  body: Node[];
}

/** How far under the band step 2's second recording sits. */
const UNDER_BY_HZ = 15;
/** Step 2's recording for tracking only, which has no band to place it against. */
const TRACKING_EXAMPLE_HZ = 180;

const chosenProfile = (ctx: StepContext) => ctx.profiles.find(profile => profile.key === ctx.choice);
const chosenBand = (ctx: StepContext): Range | null => chosenProfile(ctx)?.target_bands.pitch ?? null;

export function chooseStep(ctx: StepContext): Step {
  return { heading: 'Choose a starting point', body: [
    el('p', { class: 'va-body', text: 'A profile sets your bands, the ranges you practise toward. Each reference describes voices '
      + 'listeners tend to hear that way, not you, and you can change it any time.' }),
    el('div', { class: 'va-card va-first-run__choices', children: [radioGroup({
      label: 'Starting point', rows: true, value: ctx.choice, onChange: ctx.choose, options: ctx.profiles.map(profileOption),
    })] }),
  ] };
}

// A recording's pitch against the band, as a Standing band-scale with its caption under it.
function example(value: number, band: Range | null, caption: string, underlay: Array<Range & { label: string }> | undefined): Node[] {
  return [
    bandScale({
      metric: 'pitch', size: 'standing', label: 'Pitch', value, band, unit: 'Hz', fallback: METRICS[0].scale, underlay,
      reading: bandReading('pitch', value, band, 'Hz', { noBand: 'No band' }),
    }),
    el('p', { class: 'va-caption', text: caption }),
  ];
}

/** Two recordings against the chosen profile's pitch band, or one rail and dot for tracking only. */
export function bandStep(ctx: StepContext): Step {
  const band = chosenBand(ctx);
  const examples = el('div', { class: 'va-first-run__examples' });
  const draw = (coding: boolean) => {
    const underlay = coding ? referenceRanges(ctx.profiles).pitch : undefined;
    examples.replaceChildren(...(band ? [
      ...example(Math.round((band.low + band.high) / 2), band, 'Inside your band: the band fills in.', underlay),
      ...example(band.low - UNDER_BY_HZ, band, `${UNDER_BY_HZ} Hz under your band: a line shows how far. A distance, not a score.`, underlay),
    ] : example(TRACKING_EXAMPLE_HZ, null, 'No band: the dot shows where a recording sits.', underlay)));
  };
  draw(ctx.coding);
  const coding = el('div', { class: 'va-card va-first-run__coding', children: [
    switchControl({ label: 'Gender coding', checked: ctx.coding, onChange: on => ctx.setCoding(on).then(() => draw(on)) }),
    el('p', { class: 'va-caption', text: GENDER_CODING_CAPTION }),
  ] });
  if (!band) {
    return { heading: 'How your numbers read', body: [
      el('p', { class: 'va-body', text: 'Every measurement sits on a scale. Tracking only draws no band, so each recording is a dot '
        + 'on the rail, and Home shows how your numbers move over time.' }),
      examples, coding,
    ] };
  }
  return { heading: 'How your band reads', body: [
    el('p', { class: 'va-body', text: 'Every measurement sits on a scale with your band on it. Here are two recordings against the '
      + `pitch band of the ${chosenProfile(ctx)!.display_name.toLowerCase()} you chose.` }),
    examples, coding,
  ] };
}

/** Where the voice stays in this build, with no controls of its own. */
export function privacyStep(): Step {
  const { heading, facts } = privacyFacts();
  return { heading, body: [el('dl', { class: 'va-card va-first-run__facts', children: facts.map(fact => el('div', { children: [
    el('dt', { class: 'va-label', text: fact.label }), el('dd', { class: 'va-body', text: fact.text }),
  ] })) })] };
}

export function startStep(ctx: StepContext): Step {
  const live = chosenBand(ctx) ? 'Speak and watch your pitch move against your band.' : 'Speak and watch your pitch move as you go.';
  return { heading: 'Where would you like to start?', body: [
    el('p', { class: 'va-body', text: 'Either works, and you can do the other any time.' }),
    startChoice({ icon: 'mic', title: 'Practise live', onPress: () => ctx.start('practice'),
      caption: live + ' Uses your microphone; nothing is kept unless you save it.' }),
    startChoice({ icon: 'upload', title: 'Analyze a recording', onPress: () => ctx.start('studio'),
      caption: 'Read a short passage into any recorder app, then add the file. Studio gives you the full reading.' }),
    el('p', { class: 'va-caption', text: 'You can run this setup again from Settings.' }),
  ] };
}
