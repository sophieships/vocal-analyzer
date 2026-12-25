/*
 * Practice's microphone (SYSTEM-STATES.md §4 "Microphone"): Take settings'
 * Microphone field, which names the microphone and chooses it once the browser shares device
 * names, with the input level under it while Practice is idle (the transport shows the same name and
 * level); the notice while the browser's own prompt is open; and the recovery page in place of the
 * gauge when the browser blocks the microphone or has none.
 */
import { whereAudioGoes } from '../audio-privacy';
import { button } from '../components/button';
import { notice } from '../components/notice';
import { placeSheetNotice } from '../components/sheet';
import { select } from '../components/select';
import {
  followLevel,
  type MicrophoneError,
  microphoneError,
  microphonePermission,
  openMicrophone,
  setupFingerprint,
} from '../microphone-access';
import { realtimeClient } from '../realtime-client';
import { icon } from '../components/icons';
import { el, inlineNodes, setText } from '../shared/dom-helpers';
import { readViewState, writeViewState } from '../shared/view-storage';

type Browser = 'chrome' | 'firefox' | 'safari';

const BROWSERS: Array<{ value: Browser; label: string }> = [
  { value: 'chrome', label: 'Chrome or Edge' },
  { value: 'firefox', label: 'Firefox' },
  { value: 'safari', label: 'Safari' },
];

// How to allow the microphone again in each browser, ending at the circle that reads Try again.
const STEPS: Record<Browser, string[]> = {
  chrome: [
    'Click the site settings icon at the left end of the address bar.',
    'Set Microphone to Allow.',
    'Come back here and press Try again.',
  ],
  firefox: [
    'Select the crossed-out microphone icon to the left of the web address.',
    'Clear Blocked next to Use the microphone.',
    'Come back here and press Try again.',
  ],
  safari: [
    'Tap aA at the left of the address bar.',
    'Tap Website Settings, then set Microphone to Allow.',
    'Come back here and tap Try again.',
  ],
};

// The chosen microphone's device id, remembered in this browser.
const DEVICE_KEY = 'va.practice.microphone';
// When Practice has the microphone on, the same in every build; the waiting notice says it.
const MICROPHONE_ON =
  'After you allow it, Practice turns the microphone on to show your level whenever Practice is on screen ' +
  'between takes. It records from Start until you press Stop, the take reaches its length limit or you leave the tab.';
const uploadInstead = () =>
  el('a', {
    class: 'va-btn va-btn--secondary',
    attrs: { href: '#recordings' },
    children: [icon('upload', 18), el('span', { text: 'Add a recording instead' })],
  });
// What the Select reads with no named input: before the browser shares names, or with none found.
const unnamed = (missing: boolean, value = '') =>
  el('option', { text: missing ? 'No microphone' : 'Default microphone', attrs: { value } });

function thisBrowser(): Browser {
  const agent = navigator.userAgent;
  if (/Firefox\//.test(agent)) return 'firefox';
  if (/Safari\//.test(agent) && !/Chrome|Chromium|Edg\//.test(agent)) return 'safari';
  return 'chrome';
}

// True where this browser can capture at all; elsewhere the take's own start says what is missing.
function capturable() {
  return !!navigator.mediaDevices?.getUserMedia && realtimeClient.isSupported().ok;
}

export function createMicrophone(host: {
  /** The top of Practice's content column, where the waiting notice goes. */
  noticeSlot: HTMLElement;
  /** Practice's main element: `data-mic-problem` on it puts the recovery page in the gauge's place. */
  main: HTMLElement;
  /** The circle reads Try again while the recovery page shows, and Start otherwise. */
  setStartLabel(label: 'Start' | 'Try again'): void;
  /** Moves the focus to the circle. */
  focusStart(): void;
  /** Hears the setup tag of the microphone the idle level opened, the tag a take saves: null when the
   * browser gives none, and undefined while no microphone is open. */
  onSetup(tag: string | null | undefined): void;
}) {
  // The inputs' Select, filled once the browser shares their names; until then it reads the default.
  const picker = select({
    label: 'Microphone',
    options: [{ value: '', label: 'Default microphone' }],
    value: '',
    onChange: () => {
      writeViewState(DEVICE_KEY, choice.value);
      setName(choice.selectedOptions[0]?.textContent ?? null);
      chosen = choice.value;
      quiet();
      retry();
    },
  });
  const choice = picker.control;
  choice.disabled = true;
  const fill = el('span', { class: 'va-mic__fill' });
  const level = el('span', {
    class: 'va-mic__level',
    attrs: { 'aria-hidden': 'true', hidden: '' },
    children: [fill],
  });
  const field = el('div', { class: 'va-mic', children: [picker.root, level] });
  let inputs: MediaDeviceInfo[] = [];
  // The inputs when they were last listed by name, and the id of the one the level opened last, which can be
  // another one than it asked for. Null until the browser says which one opened.
  let lastNamed: MediaDeviceInfo[] | undefined;
  let opened: string | null = null;
  // The choice when the inputs were last compared; the Select can already show another one while an input opens.
  let chosen = '';
  // A list came while an input was opening.
  let missedList = false;
  const recovery = el('div', { class: 'va-mic-recovery' });
  let granted = false;
  let namesHidden = false;
  // The newest request for the list of inputs. An older one that answers later no longer counts.
  let newestList: Promise<void> | undefined;
  // Practice is built with no take, so idle; syncTransport says when that changes.
  let wantLevel = true;
  let listening: (() => void) | null = null;
  // `opening` says an open is pending; `openGeneration` grows with each open and each stop, so a stale
  // open is never taken for the newest.
  let opening = false;
  let openGeneration = 0;
  // Set while the level must not open an input by itself: the last one ended, did not open or is
  // another one now. Opening an input can itself fire `devicechange`, and a browser can ask again for
  // another input. A choice, Start or a return to Practice ends it. When the input is another one, a
  // permission for all inputs ends it too.
  let held: object | null = null;
  let waiting: HTMLElement | null = null;
  let problemOpener: HTMLElement | null = null;
  // The chosen input's name once the browser shares it, the idle level while it runs, and who hears of them.
  let deviceName: string | null = null;
  let idleLevel: number | null = null;
  const watchers: Array<{ name(): void; level(value: number | null): void }> = [];
  function showLevel(value: number | null) {
    idleLevel = value;
    fill.style.width = Math.round((value ?? 0) * 100) + '%';
    watchers.forEach((watcher) => watcher.level(value));
  }
  function setName(text: string | null) {
    deviceName = text;
    watchers.forEach((watcher) => watcher.name());
  }
  // One input or none leaves nothing to choose, and a take keeps the one it opened.
  function lockChoice() {
    choice.disabled = choice.options.length < 2 || !wantLevel;
  }

  // Names and lists the inputs; names come only once the site may use the microphone.
  function showInputs(devices: MediaDeviceInfo[]) {
    const listed = devices.filter((device) => device.kind === 'audioinput');
    const named = listed.filter((device) => device.deviceId && device.label);
    // With no input at all, or without names after one failed, the browser may have taken its
    // permission back, and opening another input would ask for it.
    if (!listed.length || (held && !named.length)) granted = false;
    // The browser stops naming the inputs when its permission runs out. Some may be gone by now, so none
    // is offered or named until the next open brings the names back. That open still asks for the choice.
    namesHidden = inputs.length > 0 && listed.length > 0 && !named.length;
    if (namesHidden) {
      choice.replaceChildren(unnamed(false, choice.value));
      setName(null);
      follow(wantLevel);
      return;
    }
    inputs = named;
    granted ||= inputs.length > 0;
    // The one chosen on this page, else the one this browser remembers, else the one that opened, else
    // the system default.
    const used =
      [chosen, readViewState(DEVICE_KEY), opened, 'default']
        .map((id) => inputs.find((device) => device.deviceId === id))
        .find(Boolean) ?? inputs[0];
    choice.replaceChildren(
      ...(inputs.length
        ? inputs.map((device) =>
            el('option', {
              text: device.label.replace(/^Default - /, ''),
              attrs: { value: device.deviceId },
            })
          )
        : [unnamed(host.main.dataset.micProblem === 'missing')])
    );
    if (used) choice.value = used.deviceId;
    // Which input is opening is not known yet, so the inputs are listed again, and compared, once it is.
    if (opening) missedList = true;
    else compareInputs();
    lockChoice();
    setName(used ? choice.selectedOptions[0].textContent : null);
    follow(wantLevel);
  }

  // An input that opens or closes can fire `devicechange` too, so the level reopens only when an input
  // it uses is another one. Reopening on every event would never end there.
  function compareInputs() {
    const now = choice.value;
    const moved = now !== chosen && now !== opened;
    // The system default's entry keeps its id when another device becomes the default. Its label then
    // changes, and its group unless one sound chip has both.
    const replaced = [now, opened].some((id) => {
      const [last, next] = [lastNamed, inputs].map((list) => list?.find((d) => d.deviceId === id));
      return last && (last.groupId !== next?.groupId || last.label !== next.label);
    });
    // The first names say nothing new to a level that is off.
    if (replaced || (moved && (lastNamed || listening))) {
      const change = {};
      held = change;
      void microphonePermission().then((permission) => {
        if (permission !== 'granted' || held !== change) return;
        held = null;
        follow(wantLevel);
      });
    }
    chosen = now;
    if (inputs.length) lastNamed = inputs;
  }

  function refresh() {
    const list: Promise<void> | undefined = navigator.mediaDevices?.enumerateDevices?.().then(
      (devices) => {
        if (list === newestList) showInputs(devices);
      },
      () => {
        if (list === newestList) setName(null);
      }
    );
    newestList = list;
    return list;
  }

  function deviceId() {
    return choice.value || undefined;
  }

  // The idle level runs while Practice shows with no take, the tab is visible and the site may
  // use the microphone. A take opens its own capture, so the level lets go of it first.
  // While idle, the setup tag is the one of the input the level has open, and is not known without one.
  function follow(idle: boolean) {
    if (!idle) quiet();
    wantLevel = idle;
    lockChoice();
    const on =
      idle &&
      granted &&
      !held &&
      capturable() &&
      window.location.hash === '#practice' &&
      document.visibilityState === 'visible';
    level.hidden = !on;
    if (!on) {
      quiet();
      return;
    }
    if (listening || opening) return;
    const token = ++openGeneration;
    opening = true;
    opened = null;
    host.onSetup(undefined);
    openMicrophone(deviceId()).then(
      (stream) => {
        if (token !== openGeneration) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        opening = false;
        // The microphone is on, so no page says that it is blocked. Nobody pressed for that just now, so
        // the focus moves only when it would be lost with the page.
        const focused = recovery.contains(document.activeElement);
        problemOpener = null;
        clearProblem();
        if (focused) host.focusStart();
        showLevel(0);
        listening = followLevel(stream, showLevel);
        const [track] = stream.getAudioTracks();
        opened = track.getSettings().deviceId ?? 'default';
        if (namesHidden || missedList) void refresh();
        missedList = false;
        track.onended = () => {
          if (token === openGeneration) fail();
        };
        setupFingerprint(track).then(
          (tag) => {
            if (token === openGeneration) host.onSetup(tag ?? null);
          },
          (error) => {
            console.warn('The microphone could not be identified.', error);
            if (token === openGeneration) host.onSetup(null);
          }
        );
      },
      (error) => {
        if (token !== openGeneration) return;
        console.warn('The idle microphone level could not start.', error);
        fail();
      }
    );
  }
  // Stops the level. An open or a tag still pending for it no longer counts, and neither does its
  // input's tag. A take's tag stands until the take ends: `wantLevel` is false from the take's start.
  function quiet() {
    openGeneration += 1;
    opening = false;
    listening?.();
    listening = null;
    if (idleLevel !== null) showLevel(null);
    if (wantLevel) host.onSetup(undefined);
  }

  // The person chose an input or came back to the page, so the level may try again. Named inputs say
  // that the site may use the microphone again.
  function retry() {
    held = null;
    if (granted) follow(wantLevel);
    else void refresh();
  }

  // An input ended, did not open or was refused, so the browser may have taken its permission back. A
  // new list says whether it did, and no device event after it makes the level ask for the microphone.
  function fail() {
    held = {};
    granted = false;
    follow(wantLevel);
    void refresh();
  }

  function showProblem(problem: MicrophoneError['problem']) {
    problemOpener ??= document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const denied = problem === 'denied';
    const warning = notice({
      kind: 'warning',
      title: denied ? 'Your browser blocked the microphone' : 'No microphone was found.',
      caption: denied
        ? 'Practice needs it to hear you. Nothing was recorded.'
        : 'Connect a microphone, then press Try again.',
    });
    warning.setAttribute('tabindex', '-1');
    const parts: Node[] = [warning];
    if (denied) {
      const heading = el('h3', { class: 'va-mic-recovery__heading' });
      const steps = el('ol', { class: 'va-mic-recovery__steps' });
      const show = (browser: Browser) => {
        setText(
          heading,
          'Allow the microphone in ' + BROWSERS.find((option) => option.value === browser)!.label
        );
        steps.replaceChildren(...STEPS[browser].map((step) => el('li', { text: step })));
      };
      show(thisBrowser());
      // The other browsers' steps are one press away: the Quiet button gives its place to their Select.
      const others = select({
        label: 'Browser',
        options: BROWSERS,
        value: thisBrowser(),
        onChange: show,
      });
      const reveal = button({
        label: 'Steps for another browser',
        kind: 'quiet',
        onPress: () => {
          reveal.replaceWith(others.root);
          others.control.focus();
        },
      });
      parts.push(
        heading,
        steps,
        el('div', { class: 'va-mic-recovery__actions', children: [reveal, uploadInstead()] })
      );
    } else parts.push(uploadInstead());
    recovery.replaceChildren(...parts);
    placeSheetNotice(recovery);
    host.main.dataset.micProblem = problem;
    if (!denied) {
      choice.replaceChildren(unnamed(true));
      inputs = [];
      lockChoice();
      setName(null);
    }
    host.setStartLabel('Try again');
    warning.focus();
  }

  function clearProblem() {
    if (!host.main.dataset.micProblem) return;
    delete host.main.dataset.micProblem;
    recovery.replaceChildren();
    host.setStartLabel('Start');
    if (problemOpener?.isConnected) problemOpener.focus();
    problemOpener = null;
  }

  // The progress notice while the browser's prompt is open; it takes focus, and gives it back to
  // `opener` when it goes, unless the recovery page took it.
  function wait(on: boolean, opener: HTMLElement | null) {
    const focused = !!waiting && waiting === document.activeElement;
    waiting?.remove();
    waiting = on
      ? notice({
          kind: 'progress',
          title: 'Waiting for your browser',
          caption: [
            'Choose Allow in its prompt to start. ' + MICROPHONE_ON + ' ',
            ...inlineNodes(whereAudioGoes('voice')),
          ],
        })
      : null;
    if (waiting) {
      waiting.setAttribute('tabindex', '-1');
      host.noticeSlot.prepend(waiting);
      placeSheetNotice(waiting);
      waiting.focus();
    } else if (focused && opener?.isConnected) opener.focus();
  }

  navigator.mediaDevices?.addEventListener?.('devicechange', () => void refresh());
  document.addEventListener('visibilitychange', retry);
  window.addEventListener('hashchange', retry);
  void refresh();

  return {
    /** Take settings' Microphone section: the inputs' Select and the idle level under it. */
    field,
    recovery,
    refresh,
    deviceId,
    follow,
    showProblem,
    /** The browser refused a take the microphone. Called before the transport is idle again, so the level does not ask once more. */
    refused: fail,
    /** The chosen input's name once the browser shares names; null before. */
    name: () => deviceName,
    /** The idle level, 0 to 1, while it runs; null while it is off. */
    level: () => idleLevel,
    /** Hears of a new input name and of each idle level (null when the level stops). */
    watch(watcher: { name(): void; level(value: number | null): void }) {
      watchers.push(watcher);
    },
    /**
     * Resolves true when a take may open the microphone: the site may use it, or the browser just
     * allowed it at its prompt. A block or a missing microphone shows the recovery page. Once `start` is
     * aborted, this opens no prompt and takes back the notice of one that is open.
     */
    async ready(opener: HTMLElement | null, start: AbortSignal): Promise<boolean> {
      if (!capturable()) return true;
      // Device names mean the site may already use the microphone, whatever the Permissions API says.
      if (!granted) await refresh();
      const permission = granted ? 'granted' : await microphonePermission();
      if (start.aborted) return false;
      quiet();
      held = null;
      if (permission === 'granted') {
        granted = true;
        clearProblem();
        return true;
      }
      wait(permission === 'prompt', opener);
      start.onabort = () => wait(false, opener);
      try {
        (await openMicrophone(deviceId())).getTracks().forEach((track) => track.stop());
      } catch (error) {
        if (start.aborted) return false;
        wait(false, opener);
        const refused = microphoneError(error);
        if (!refused) throw error;
        showProblem(refused.problem);
        return false;
      }
      granted = true;
      void refresh();
      if (start.aborted) return false;
      wait(false, opener);
      clearProblem();
      return true;
    },
  };
}
