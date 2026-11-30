// source=web/app/components/empty-state.ts
// component=Empty state
import figma from 'figma';

const instance = figma.selectedInstance;
const action = instance.getBoolean('Show action')
  ? figma.code`
action: { label: "Add recording", onPress: onUpload },`
  : '';
const note = instance.getBoolean('Show note')
  ? figma.code`
note: whereAudioGoes("files"),`
  : '';

export default {
  id: 'empty-state',
  example: figma.code`emptyState({
  title: "No recordings yet",
  body: "Add a recording to see its pitch, resonance and expressiveness against your bands.",${action}${note}
})`,
};
