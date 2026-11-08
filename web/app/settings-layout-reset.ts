import { button } from './components/button';
import { saveStatus } from './components/save-status';
import { pendingDeletes } from './pending-deletes';
import { prefs } from './prefs';
import { settingRow } from './settings-row';
import * as S from './settings-summaries';

// Per-surface panel layout, in Layout and setup: Reset all layouts. SETTINGS.md "Destructive
// actions": the reset shows at once with the undo bar, and is saved when the bar ends or Settings
// is left.
const LAYOUT_RESET = "layout-reset";
const status = saveStatus();
// Called when what the section's summary names changed.
let onChanged: () => void = () => undefined;

export function buildLayoutResetRow(changed: () => void): HTMLElement {
  onChanged = changed;
  return settingRow("Per-surface panel layout",
    "Practice remembers which live gauges it shows. Reset puts it back to the standard gauges.",
    button({ label: "Reset all layouts", kind: "secondary", dense: true, onPress: resetLayouts }), status.root);
}

/** The section's summary, which names the reset while its undo bar is up. */
export function layoutResetSummary(): string {
  return S.layoutSummary(pendingDeletes.isPending(LAYOUT_RESET) ? undefined : prefs.get()?.layout ?? undefined);
}

function resetLayouts() {
  pendingDeletes.defer({
    keys: [LAYOUT_RESET], label: "layouts", undoMessage: "Reset all layouts to the standard gauges",
    hide: () => onChanged(),
    commit() {
      status.saving();
      return prefs.patch({ layout: { practice: [] } }).then(() => undefined);
    },
    restore: () => onChanged(),
    committed() {
      status.saved();
      onChanged();
    },
    failed(err) {
      console.warn("Layout reset failed", err);
      status.failed("Your layouts are unchanged.", resetLayouts);
    },
  });
}
