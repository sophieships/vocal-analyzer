import { applicationMode } from './application/bootstrap';

/** Where recorded and uploaded audio goes in this build. */
export function audioPrivacy(): string {
  return applicationMode === 'browser'
    ? 'Your recordings are analyzed in this browser and saved on this device; they are not uploaded.'
    : 'Your recordings are sent to the vocal-analyzer server this page comes from, which analyzes and stores them.';
}
