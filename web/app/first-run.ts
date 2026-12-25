// First run (SETTINGS.md "First run"): four full-screen steps with no header or
// tab bar. It opens when the app starts with no goal profile chosen, unless this browser skipped
// setup or the goal notice already asks someone on the old feminine default (goal-notice.ts), and again
// from Settings' "Run first-time setup again"; the sample's link opens the sample instead. The
// chosen profile saves on leaving step 3, through the call Settings' profile radio uses; Skip setup
// saves tracking only and opens Practice.
import { application } from './application/bootstrap';
import { SAMPLE_ROUTE } from './adapters/sample-recording';
import { effectiveBand } from './application/targets';
import { brandMark } from './components/brand-mark';
import { button } from './components/button';
import { saveStatus } from './components/save-status';
import { stepper } from './components/stepper';
import {
  bandStep,
  chooseStep,
  privacyStep,
  startStep,
  type SetupProfile,
  type Step,
  type StepContext,
} from './first-run-steps';
import { prefs, type Preferences } from './prefs';
import { saveChange, saveGoalProfile } from './settings-save';
import { setControlLocked } from './shared/control-lock';
import { el } from './shared/dom-helpers';
import { parseRoute } from './studio/routes';
import { readViewState, writeViewState } from './shared/view-storage';

const TRACKING_ONLY = 'custom_tracking_only';
/** This browser's record that setup was skipped, so a tracking-only save that failed does not bring it back. */
const SKIPPED_KEY = 'va-first-run';
const STEP_NAMES = ['Choose a starting point', 'How your band reads', 'Privacy', 'Where to start'];
const STEPS: Array<(ctx: StepContext) => Step> = [chooseStep, bandStep, privacyStep, startStep];

const state = {
  step: 0,
  choice: '',
  profiles: [] as SetupProfile[],
  /** Opened from Settings by someone who already has a profile: Skip then keeps it. */
  rerun: false,
  /** Where a skipped rerun returns to. */
  returnTo: 'practice',
  busy: false,
};
const status = saveStatus();
const footer = el('div', { class: 'va-first-run__foot' });
const continueButton = button({ label: 'Continue', kind: 'primary', onPress: next });
const root = el('div', { class: 'va-first-run' });

function context(): StepContext {
  return {
    profiles: state.profiles,
    choice: state.choice,
    choose(key) {
      state.choice = key;
      drawFooter();
    },
    start: finish,
  };
}

// Draws the step and moves focus to its heading, so a screen reader starts each step at its top.
function render() {
  const step = STEPS[state.step](context());
  const heading = el('h1', {
    class: 'va-page va-first-run__heading',
    text: step.heading,
    attrs: { id: 'first-run-heading', tabindex: '-1' },
  });
  root.replaceChildren(
    el('div', {
      class: 'va-first-run__top',
      children: [
        brandMark(32),
        el('span', { class: 'va-wordmark', text: 'Vocal Analyzer' }),
        state.step < 3 ? button({ label: 'Skip setup', kind: 'quiet', onPress: skip }) : null,
      ],
    }),
    stepper({ label: 'Setup steps', steps: STEP_NAMES, current: state.step }),
    el('section', {
      class: 'va-first-run__body',
      attrs: { 'aria-labelledby': 'first-run-heading' },
      children: [
        el('p', { class: 'va-caption', text: `Step ${state.step + 1} of ${STEPS.length}` }),
        heading,
        ...step.body,
      ],
    }),
    footer
  );
  drawFooter();
  window.scrollTo(0, 0);
  heading.focus();
}

// Continue is disabled, with the reason as its label, until a starting point is chosen.
function drawFooter() {
  const waiting = state.step === 0 && !state.choice;
  continueButton.textContent = waiting ? 'Choose a starting point to continue' : 'Continue';
  continueButton.disabled = waiting;
  setControlLocked(continueButton, state.busy);
  footer.replaceChildren(
    ...[
      state.step < 3 ? continueButton : null,
      state.step === 2 ? status.root : null,
      state.step === 0
        ? el('p', {
            class: 'va-caption',
            text: state.rerun
              ? 'Skipping keeps your profile as it is.'
              : 'Skipping starts you on tracking only, with no bands.',
          })
        : null,
      state.step > 0
        ? el('div', {
            class: 'va-first-run__links',
            children: [
              button({ label: 'Back', kind: 'quiet', onPress: () => go(state.step - 1) }),
              state.step === 3
                ? button({
                    label: 'Go to Practice instead',
                    kind: 'quiet',
                    onPress: () => finish('practice'),
                  })
                : null,
            ],
          })
        : null,
    ].filter((node) => node !== null)
  );
}

function go(step: number) {
  state.step = step;
  render();
}

// Leaving step 3 saves the profile, so Skip on steps 1–3 can still start on tracking only.
function next() {
  if (state.step < 2) return go(state.step + 1);
  const name = state.profiles.find((profile) => profile.key === state.choice)?.display_name;
  // The footer shows whether the profile is saving: busy while it is, idle again after a failure.
  void saveChange(status, {
    value: true,
    read: () => state.busy,
    show(busy) {
      state.busy = busy;
      setControlLocked(continueButton, busy);
    },
    save: () =>
      saveGoalProfile(state.choice).then(() => {
        state.busy = false;
        go(3);
      }),
    inEffect: () =>
      state.rerun
        ? 'Your profile is unchanged.'
        : `${name} is not saved yet; you are on tracking only.`,
  });
}

function skip() {
  if (state.rerun) return finish(state.returnTo);
  if (state.busy) return;
  state.busy = true;
  writeViewState(SKIPPED_KEY, 'skipped');
  void saveGoalProfile(TRACKING_ONLY)
    .catch((error: unknown) => {
      console.warn(
        'First run: tracking only did not save; this browser skips setup all the same.',
        error
      );
    })
    .then(() => finish('practice'));
}

function finish(route: string) {
  root.remove();
  delete document.documentElement.dataset.firstRun;
  state.busy = false;
  // Recordings' upload button opens the file picker, which a browser allows only inside this press.
  if (route === 'recordings') document.getElementById('upload-btn')?.click();
  // The page under first run may already be the one chosen; it reads its data again on arrival.
  if (parseRoute().route === route) window.dispatchEvent(new HashChangeEvent('hashchange'));
  else window.location.hash = route;
}

/** `profile` with the pitch band it would have in effect: a saved custom band stays over any reference profile's. */
function withPitchInEffect(
  profile: SetupProfile,
  overrides: Preferences['target_overrides']
): SetupProfile {
  const pitch = profile.target_bands.pitch;
  if (!pitch) return profile;
  const band = { ...pitch, ...effectiveBand(pitch, overrides?.pitch) };
  const customPitch = band.low !== pitch.low || band.high !== pitch.high;
  return { ...profile, customPitch, target_bands: { ...profile.target_bands, pitch: band } };
}

/** Opens first run at step 1. From Settings (`rerun`), the saved profile starts chosen. */
export function openFirstRun(rerun = false): Promise<void> {
  return Promise.all([
    application.getConfig(),
    application.getProfiles(),
    // Only someone who already set up can have a custom band, so a new person never waits for this.
    prefs.get() ?? (rerun ? prefs.load().catch(() => null) : null),
  ]).then(([config, list, preferences]) => {
    Object.assign(state, {
      step: 0,
      busy: false,
      rerun,
      returnTo: parseRoute().route,
      profiles: list.profiles.map((profile) =>
        withPitchInEffect(profile, preferences?.target_overrides)
      ),
      choice: rerun && config.goal_profile_chosen ? config.goal_profile : '',
    });
    status.clear();
    document.documentElement.dataset.firstRun = '';
    document.body.append(root);
    render();
  });
}

/** Opens first run when the app starts for someone with no goal profile chosen, except at the sample's link. */
export function startFirstRun(): Promise<void> {
  return application
    .getConfig()
    .then((config) => {
      const asked =
        window.location.hash !== '#' + SAMPLE_ROUTE &&
        !config.goal_profile_chosen &&
        config.goal_profile_origin !== 'legacy_default' &&
        readViewState(SKIPPED_KEY) !== 'skipped';
      return asked ? openFirstRun() : undefined;
    })
    .catch((error: unknown) => {
      console.warn('First run did not open: the settings or profiles could not be read.', error);
    });
}
