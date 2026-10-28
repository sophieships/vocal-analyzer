// First run (SETTINGS.md "First run", #1083 items 1–5): four full-screen steps with no header or
// tab bar. It opens when the app starts with no goal profile chosen, unless this browser skipped
// setup or Home already asks someone on the old feminine default (home-goal-notice.ts), and again
// from Settings' "Run first-time setup again". The chosen profile saves on leaving step 3, through
// the call Settings' profile radio uses; Skip setup saves tracking only and opens Home.
import { application } from './application/bootstrap';
import type { Contracts } from './application/contracts';
import { brandMark } from './components/brand-mark';
import { button } from './components/button';
import { saveStatus } from './components/save-status';
import { stepper } from './components/stepper';
import { bandStep, chooseStep, privacyStep, startStep, type Step, type StepContext } from './first-run-steps';
import { genderPrefs } from './gender-prefs';
import { saveChange, saveGoalProfile } from './settings-save';
import { el } from './shared/dom-helpers';
import { parseRoute } from './studio/routes';
import { readViewState, writeViewState } from './view-storage';

const TRACKING_ONLY = 'custom_tracking_only';
/** This browser's record that setup was skipped, so a tracking-only save that failed does not bring it back. */
const SKIPPED_KEY = 'va-first-run';
const STEP_NAMES = ['Choose a starting point', 'How your band reads', 'Privacy', 'Where to start'];
const STEPS: Array<(ctx: StepContext) => Step> = [chooseStep, bandStep, privacyStep, startStep];

const state = {
  step: 0,
  choice: '',
  profiles: [] as Contracts['Profiles']['profiles'],
  coding: false,
  /** Opened from Settings by someone who already has a profile: Skip then keeps it. */
  rerun: false,
  /** Where a skipped rerun returns to. */
  returnTo: 'home',
  busy: false,
};
const status = saveStatus();
const footer = el('div', { class: 'va-first-run__foot' });
const root = el('div', { class: 'va-first-run' });

function context(): StepContext {
  return {
    profiles: state.profiles, choice: state.choice, coding: state.coding,
    choose(key) { state.choice = key; drawFooter(); },
    setCoding(on) { state.coding = on; return genderPrefs.setGlobal(on); },
    start: finish,
  };
}

// Draws the step and moves focus to its heading, so a screen reader starts each step at its top.
function render() {
  const step = STEPS[state.step](context());
  const heading = el('h1', { class: 'va-page va-first-run__heading', text: step.heading, attrs: { id: 'first-run-heading', tabindex: '-1' } });
  root.replaceChildren(
    el('div', { class: 'va-first-run__top', children: [
      brandMark(32), el('span', { class: 'va-wordmark', text: 'Vocal Analyzer' }),
      state.step < 3 ? button({ label: 'Skip setup', kind: 'quiet', onPress: skip }) : null,
    ] }),
    stepper({ label: 'Setup steps', steps: STEP_NAMES, current: state.step }),
    el('section', { class: 'va-first-run__body', attrs: { 'aria-labelledby': 'first-run-heading' }, children: [
      el('p', { class: 'va-caption', text: `Step ${state.step + 1} of ${STEPS.length}` }), heading, ...step.body,
    ] }),
    footer,
  );
  drawFooter();
  window.scrollTo(0, 0);
  heading.focus();
}

// Continue is disabled, with the reason as its label, until a starting point is chosen.
function drawFooter() {
  const waiting = state.step === 0 && !state.choice;
  footer.replaceChildren(...[
    state.step < 3 ? button({ label: waiting ? 'Choose a starting point to continue' : 'Continue', kind: 'primary',
      disabled: waiting || state.busy, onPress: next }) : null,
    state.step === 2 ? status.root : null,
    state.step === 0 ? el('p', { class: 'va-caption', text: state.rerun ? 'Skipping keeps your profile as it is.'
      : 'Skipping starts you on tracking only, with no bands.' }) : null,
    state.step > 0 ? el('div', { class: 'va-first-run__links', children: [
      button({ label: 'Back', kind: 'quiet', onPress: () => go(state.step - 1) }),
      state.step === 3 ? button({ label: 'Go to Home instead', kind: 'quiet', onPress: () => finish('home') }) : null,
    ] }) : null,
  ].filter(node => node !== null));
}

function go(step: number) {
  state.step = step;
  render();
}

// Leaving step 3 saves the profile, so Skip on steps 1–3 can still start on tracking only.
function next() {
  if (state.step < 2) return go(state.step + 1);
  const name = state.profiles.find(profile => profile.key === state.choice)?.display_name;
  void saveChange(status, {
    apply() { state.busy = true; drawFooter(); },
    save: () => saveGoalProfile(state.choice).then(() => { state.busy = false; go(3); }),
    revert() { state.busy = false; drawFooter(); },
    inEffect: () => state.rerun ? 'Your profile is unchanged.' : `${name} is not saved yet; you are on tracking only.`,
  });
}

function skip() {
  if (state.rerun) return finish(state.returnTo);
  if (state.busy) return;
  state.busy = true;
  writeViewState(SKIPPED_KEY, 'skipped');
  void saveGoalProfile(TRACKING_ONLY).catch((error: unknown) => {
    console.warn('First run: tracking only did not save; this browser skips setup all the same.', error);
  }).then(() => finish('home'));
}

function finish(route: string) {
  root.remove();
  delete document.documentElement.dataset.firstRun;
  state.busy = false;
  // Studio's upload button opens the file picker, which a browser allows only inside this press.
  if (route === 'studio') document.getElementById('upload-btn')?.click();
  // The page under first run may already be the one chosen; it reads its data again on arrival.
  if (parseRoute().route === route) window.dispatchEvent(new HashChangeEvent('hashchange'));
  else window.location.hash = route;
}

/** Opens first run at step 1. From Settings (`rerun`), the saved profile starts chosen. */
export function openFirstRun(rerun = false): Promise<void> {
  return Promise.all([application.getConfig(), application.getProfiles()]).then(([config, list]) => {
    Object.assign(state, {
      step: 0, busy: false, rerun, returnTo: parseRoute().route, profiles: list.profiles,
      choice: rerun && config.goal_profile_chosen ? config.goal_profile : '', coding: config.show_classification !== false,
    });
    status.clear();
    document.documentElement.dataset.firstRun = '';
    document.body.append(root);
    render();
  });
}

/** Opens first run when the app starts for someone with no goal profile chosen. */
export function startFirstRun(): Promise<void> {
  return application.getConfig().then((config) => {
    const asked = !config.goal_profile_chosen && config.goal_profile_origin !== 'legacy_default' && readViewState(SKIPPED_KEY) !== 'skipped';
    return asked ? openFirstRun() : undefined;
  }).catch((error: unknown) => {
    console.warn('First run did not open: the settings or profiles could not be read.', error);
  });
}
