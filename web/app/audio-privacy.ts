import { applicationMode } from './application/mode';
import type { Fact } from './components/fact-list';
import { el, type Inline } from './shared/dom-helpers';
import { isLoopbackHost } from './microphone-access';

/** Where the program that measures and saves the audio runs, from this page's point of view. */
type Place = 'this computer' | 'another host' | 'this browser';

function place(): Place {
  if (applicationMode === 'browser') return 'this browser';
  return isLoopbackHost(window.location.hostname) ? 'this computer' : 'another host';
}

/**
 * Where the person's voice (`voice`: live takes) or the files they add (`files`) go in this
 * build, from this page's host. A page forwarded to `localhost` from another computer reads as
 * this computer; the page cannot tell the difference.
 */
export function whereAudioGoes(subject: 'voice' | 'files'): Inline {
  return sentence(subject, place());
}

function sentence(subject: 'voice' | 'files', where: Place): Inline {
  // The host name and the full stop after it stay on one line, so the name never breaks at its
  // own hyphens; only a name wider than the line breaks, anywhere.
  const host = el('span', { class: 'va-host', text: window.location.hostname + '.' });
  const voice = subject === 'voice';
  switch (where) {
    case 'this browser':
      return voice
        ? 'Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing.'
        : 'Vocal Analyzer runs in this browser. It measures and saves the files you add on this device and uploads none of them.';
    case 'this computer':
      return voice
        ? 'Vocal Analyzer runs on this computer. It measures and saves your voice here and sends it nowhere else.'
        : 'Vocal Analyzer runs on this computer. It measures and saves the files you add here and sends them nowhere else.';
    case 'another host':
      return voice
        ? [
            'Vocal Analyzer runs on ',
            host,
            ' This browser sends your voice to that computer, which measures and saves it. ' +
              'Until you save or discard a take, this browser also keeps a copy.',
          ]
        : [
            'Vocal Analyzer runs on ',
            host,
            ' This browser sends the files you add to that computer, which measures and saves them.',
          ];
  }
}

export interface PrivacyFacts {
  /** One sentence naming where the voice stays. */
  heading: string;
  facts: Fact[];
}

const HEADINGS: Record<Place, string> = {
  'this browser': 'Your voice stays in this browser',
  'this computer': 'Your voice stays on your computer',
  'another host': 'Your voice goes to the computer running Vocal Analyzer',
};

const KEPT: Record<Place, string> = {
  'this browser': 'In this browser, for later visits and offline use',
  'this computer': "On this computer, in Vocal Analyzer's data folder, for your history",
  'another host': "On that computer, in Vocal Analyzer's data folder, for your history",
};

function factsFor(where: Place): PrivacyFacts {
  return {
    heading: HEADINGS[where],
    facts: [
      { label: 'Privacy', text: sentence('voice', where) },
      { label: 'Kept', text: KEPT[where] },
    ],
  };
}

/** The Privacy and Kept facts for this build and host, as first run's step 3 shows them (SETTINGS.md "First run"). */
export function privacyFacts(): PrivacyFacts {
  return factsFor(place());
}

/** The browser build's Privacy and Kept facts; the analyzer download consent lists its Privacy fact. */
export function browserPrivacyFacts(): PrivacyFacts {
  return factsFor('this browser');
}
