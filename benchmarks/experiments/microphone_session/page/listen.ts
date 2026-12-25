/** The blind listening step. The page knows a trial's id and its two clips, and nothing else. */

interface Trials {
  trials: string[];
  answered: string[];
  recorded_today: boolean;
}

const stage = document.getElementById('stage')!;
const warning = document.getElementById('warning')!;

function line(tag: string, text: string): HTMLElement {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function button(text: string, press: () => void): HTMLButtonElement {
  const node = document.createElement('button');
  node.type = 'button';
  node.textContent = text;
  node.addEventListener('click', press);
  return node;
}

function choices(question: string, type: 'radio' | 'checkbox', options: [string, string][]) {
  const field = document.createElement('fieldset');
  field.append(line('legend', question));
  const inputs = options.map(([value, text]) => {
    const input = document.createElement('input');
    input.type = type;
    input.name = question;
    input.value = value;
    const label = document.createElement('label');
    label.append(input, text);
    field.append(label);
    return input;
  });
  const picked = () => inputs.filter((input) => input.checked).map((input) => input.value);
  return { field, inputs, picked };
}

function player(trial: string, place: 1 | 2, heard: () => void): HTMLElement {
  const box = document.createElement('div');
  const audio = document.createElement('audio');
  audio.controls = true;
  audio.preload = 'auto';
  audio.src = `/api/clip/${trial}/${place}.wav`;
  audio.setAttribute('aria-label', place === 1 ? 'First' : 'Second');
  audio.addEventListener('ended', heard, { once: true });
  box.append(line('h2', place === 1 ? 'First' : 'Second'), audio);
  return box;
}

function ask(trials: string[], total: number): void {
  const [trial] = trials;
  if (!trial) {
    stage.replaceChildren(
      line('h1', 'Done'),
      line('p', 'All answers are saved. You can score now.')
    );
    return;
  }
  const played = new Set<number>();
  const brighter = choices('Which one sounds brighter?', 'radio', [
    ['first', 'First'],
    ['second', 'Second'],
    ['none', 'No difference'],
  ]);
  const changed = choices('What else changed?', 'checkbox', [
    ['pitch', 'Pitch'],
    ['weight', 'Weight'],
    ['breathiness', 'Breathiness'],
    ['nothing', 'Nothing'],
  ]);
  const next = button('Next', async () => {
    next.disabled = true;
    const body = JSON.stringify({
      id: trial,
      brighter: brighter.picked()[0],
      changed: changed.picked(),
    });
    const response = await fetch('/api/listen', { method: 'POST', body }).catch(() => null);
    if (response?.ok) {
      warning.textContent = '';
      ask(trials.slice(1), total);
    } else {
      warning.textContent = 'The answer was not saved. Check that the program still runs.';
      next.disabled = false;
    }
  });
  const refresh = () => {
    next.disabled = played.size < 2 || !brighter.picked().length || !changed.picked().length;
  };
  for (const input of changed.inputs)
    input.addEventListener('change', () => {
      // "Nothing" and a named change exclude each other.
      for (const other of changed.inputs)
        if (
          input.checked &&
          other !== input &&
          (input.value === 'nothing') !== (other.value === 'nothing')
        )
          other.checked = false;
      refresh();
    });
  for (const input of brighter.inputs) input.addEventListener('change', refresh);
  const hear = (place: 1 | 2) =>
    player(trial, place, () => {
      played.add(place);
      refresh();
    });
  refresh();
  stage.replaceChildren(
    line('h1', `Pair ${total - trials.length + 1} of ${total}`),
    line('p', 'Play both to the end, then answer. Both have the same loudness.'),
    hear(1),
    hear(2),
    brighter.field,
    changed.field,
    next
  );
  scrollTo(0, 0);
}

async function main(): Promise<void> {
  const state: Trials = await (await fetch('/api/listen')).json();
  const open = state.trials.filter((trial) => !state.answered.includes(trial));
  const begin = () => ask(open, state.trials.length);
  stage.replaceChildren(
    line('h1', 'Which one sounds brighter?'),
    line(
      'p',
      'Do this on a later day than the recording, with headphones, so that you judge what you hear and not what you remember.'
    )
  );
  if (!state.trials.length)
    stage.append(line('p', 'Listening opens when all forty cards are read.'));
  else if (state.recorded_today)
    stage.append(
      line('p', 'You recorded today. Come back tomorrow or later.'),
      button('Go on anyway', begin)
    );
  else stage.append(button('Start', begin));
}

main().catch(() => {
  warning.textContent =
    'The page could not reach the program. Check that it still runs, then reload.';
});
