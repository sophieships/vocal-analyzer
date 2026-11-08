import {forgetLibraryScroll, showLibrary, showReading} from './library-scroll';
import {studioLibrary} from './studio-library';

/**
 * Studio is two pages (#900): the library at #studio and the reading at #studio/<id>. Below
 * 1024 px input.css hides the one not shown; from 1024 px the library stays as the reading's rail
 * (studio-reading.css). Returning to the library restores its scroll position from before the row
 * was opened (library-scroll.ts) and focuses `sessionId`'s row.
 *
 * The returned function shows `page`; `open` is the reading's route argument. It returns whether
 * the header's Back takes the focus once the reading is drawn (the opened row is hidden on a
 * phone), or null when that is unchanged.
 */
export function studioPages(dashboard: HTMLElement, library: HTMLElement, isActive: () => boolean) {
  return function setStudioPage(page: 'library' | 'report', sessionId: string | null, open: string | null): boolean | null {
    if (dashboard.dataset.studioPage === page) return null;
    dashboard.dataset.studioPage = page;
    studioLibrary.markOpen(page === 'library' ? null : undefined);
    if (!isActive()) {
      forgetLibraryScroll();
      return null;
    }
    if (page === 'report') return showReading(open);
    const kept = showLibrary(library);
    if (sessionId) studioLibrary.focusRow(sessionId, {preventScroll: kept});
    return null;
  };
}
