import '../../web/app/main';
import { application, installDevice } from '../../web/app/application/bootstrap';
import { showAppError } from '../../web/app/components/app-error-notice';
import { confirmSheet } from '../../web/app/components/confirm-sheet';
import { openSheet } from '../../web/app/components/sheet';
import { pendingDeletes } from '../../web/app/pending-deletes';
import { confirmRuntimeDownload } from '../../web/app/runtime-consent';
import { studioNotices } from '../../web/app/studio/studio-notices';

window.sheetProbe = {
  application,
  showAppError,
  openSheet,
  confirmSheet,
  confirmRuntimeDownload,
  installDevice,
  studioNotices,
  pendingDeletes,
};
