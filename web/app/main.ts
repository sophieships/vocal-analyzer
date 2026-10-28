import './shell';
import { home } from './home';
import './practice/pitch-target';
import './practice/vowel-chains';
import './practice/resonance-snapshot';
import './practice';
import './settings';
import { startFirstRun } from './first-run';
import { app } from './studio/app';
import './take-recovery';
import './fold-readout';

// Studio reloads Home's lists when an analysis it followed finishes.
app.setHomeHandlers({ reload: () => home.reload() });
void startFirstRun();
