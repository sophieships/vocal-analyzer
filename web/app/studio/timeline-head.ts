import { explainControl } from '../components/explain-control';
import { openExplainSheet } from '../components/explain-sheet';
import { sectionHeader } from '../components/section-header';
import { segmented } from '../components/segmented';
import { prefs } from '../prefs';

type Zoom = 'phrase' | 'full';

const EXPLANATION = 'Pitch and resonance over the recording, with its words. The shading is your band, '
  + 'and the line across the lanes is where playback is. Press a lane to play from there; on the scrub, '
  + '← and → move 1 s and Shift with them 5 s.';

/**
 * The Timeline section's header: its title with an Explain control, and Zoom as a Phrase/Full
 * segmented control. Each load opens at the "Timeline opens at" setting (Phrase without one) and
 * passes that zoom to `setZoom`, as a press on the control does.
 */
export function renderTimelineHead(host: HTMLElement, setZoom: (zoom: Zoom) => void) {
  const zoom: Zoom = prefs.get()?.display?.default_timeline_zoom === 'full' ? 'full' : 'phrase';
  setZoom(zoom);
  host.replaceChildren(sectionHeader({
    title: 'Timeline',
    id: 'timeline-title',
    explain: explainControl({ metric: 'the timeline', onPress: opener => openExplainSheet({
      key: 'timeline', name: 'Timeline', explanation: EXPLANATION, evidence: { metrics: [] } }, opener) }),
    controls: [segmented<Zoom>({ label: 'Timeline zoom', value: zoom, onChange: setZoom,
      options: [{ value: 'phrase', label: 'Phrase' }, { value: 'full', label: 'Full' }] })],
  }));
}
