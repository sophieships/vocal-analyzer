import { applicationMode } from './application/bootstrap';
import type { Fact } from './components/fact-list';

/** Where recorded and uploaded audio goes in this build. */
export function audioPrivacy(): string {
  return applicationMode === 'browser'
    ? 'Your recordings are analyzed in this browser and saved on this device; they are not uploaded.'
    : 'Your recordings are sent to the vocal-analyzer server this page comes from, which analyzes and stores them.';
}

export interface PrivacyFacts {
  /** One sentence naming where the voice stays. */
  heading: string;
  facts: Fact[];
}

/** The browser build's Privacy and Kept facts, which the analyzer download consent also lists. */
export function browserPrivacyFacts(): PrivacyFacts {
  return { heading: 'Your voice stays in this browser', facts: [
    { label: 'Privacy', text: 'Your voice is measured on this device. Nothing is uploaded.' },
    { label: 'Kept', text: 'In this browser, for later visits and offline use' },
  ] };
}

/** The Privacy and Kept facts for this build, as first run's step 3 shows them (SETTINGS.md "First run"). */
export function privacyFacts(): PrivacyFacts {
  return applicationMode === 'browser'
    ? browserPrivacyFacts()
    : { heading: 'Your voice stays on your computer', facts: [
      { label: 'Privacy', text: 'Your voice is measured by Vocal Analyzer on the computer that runs it. Nothing is sent anywhere else.' },
      { label: 'Kept', text: "On that computer, in Vocal Analyzer's data folder, for your history" },
    ] };
}
