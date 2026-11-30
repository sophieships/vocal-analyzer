// The scenes `make ui-gallery` shoots (scripts/ui-gallery.mjs): every page and its main states.
// Each entry runs on the page the previous entry left, once per width and color scheme, so a
// state that needs another one first (the recap after a running take) follows it. An entry
// throws `Skip` when the data or the run cannot produce it.

const WAIT = 15_000;
const PRACTICE_RUN_MS = 8_000;

export class Skip extends Error {}

const exact = { exact: true };
const isPhone = (page) => page.viewportSize().width < 600;

async function open(page, origin, hash) {
  // A hash-only change would be a same-document navigation and keep the last scene's state
  // (Select mode, an open sheet), so every scene starts from a fresh document.
  await page.goto('about:blank');
  await page.goto(`${origin}/${hash}`);
  await page
    .locator('body > aside.va-sidebar:visible, body > header.va-header:visible')
    .first()
    .waitFor({ timeout: WAIT });
  await page.waitForLoadState('networkidle');
}

// Opens the newest reading with the transcript at the top of the screen (on a phone, its first
// phrase in the middle) and opens that phrase's words for editing: a click on its last word, after
// Edit on a phone. Returns the row.
async function editRow(page, origin) {
  await open(page, origin, '#recordings');
  const rows = page.locator('.va-library .va-row__main');
  await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
  if (
    !(await rows
      .first()
      .waitFor({ timeout: WAIT })
      .then(
        () => true,
        () => false
      ))
  )
    throw new Skip('the library has no recording to open');
  if (!/#recordings\/./.test(await page.evaluate(() => location.hash))) await rows.first().click();
  await page.locator('[data-block="reading"] .va-reading__title').waitFor({ timeout: 60_000 });
  await page.waitForLoadState('networkidle');
  const row = page.locator('.va-trow[data-kind="phrase"]').first();
  if (!(await row.count())) throw new Skip('the reading has no phrase');
  await (isPhone(page) ? row : page.locator('#transcript-card')).evaluate(
    (node, phone) =>
      node.scrollIntoView({ block: phone ? 'center' : 'start', behavior: 'instant' }),
    isPhone(page)
  );
  if (isPhone(page))
    await page
      .locator('#transcript-card')
      .getByRole('button', { name: 'Edit', ...exact })
      .tap();
  const word = row.locator('.va-trow__word').last();
  await (isPhone(page) ? word.tap() : word.click());
  await row.locator('.va-trow__input').waitFor({ timeout: WAIT });
  return row;
}

// The open row's words with " too" at the end, once: an earlier width stored the same words.
async function addToo(row) {
  const words = row.locator('.va-trow__input');
  await words.fill(`${(await words.inputValue()).replace(/ too$/, '')} too`);
  return words;
}

// Saves the open row, Escape on a desktop and Done on a phone, and returns its underlined word.
async function saveRow(page, words) {
  if (isPhone(page))
    await page
      .locator('#transcript-card')
      .getByRole('button', { name: 'Done', ...exact })
      .tap();
  else await words.press('Escape');
  const changed = page.locator('.va-trow__word.is-changed').first();
  await changed.waitFor({ timeout: WAIT });
  return changed;
}

// Settings sections behind a Summary row on a phone and open beside an index elsewhere
// (web/app/settings-index.ts). The browser-only ones stay hidden in the installed app.
const SETTINGS_SECTIONS = ['Display', 'Analysis defaults', 'Remote access', 'Layout and setup'];

function settingsSection(name) {
  return {
    surface: 'Settings',
    name: `settings-${name.toLowerCase().replaceAll(' ', '-')}`,
    title: `Settings — ${name}`,
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      const section = page.getByRole('region', { name: new RegExp(`^${name}\\b`) });
      if (!(await section.isVisible()))
        throw new Skip(`the ${name} section is not shown in this build`);
      if (isPhone(page)) {
        await section.getByRole('button').first().click();
        return undefined;
      }
      await page
        .locator('.va-settings__index')
        .getByRole('button', { name, ...exact })
        .click();
      // Every section is open on a wider screen, so the whole page would repeat the index; the
      // band of the page around the section is the picture.
      return section;
    },
  };
}

export const STATES = [
  {
    surface: 'Progress',
    name: 'progress',
    title: 'Progress',
    async run(page, { origin }) {
      await open(page, origin, '#progress');
      await page.locator('#progress-view h1').first().waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-library',
    title: 'Recordings',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-reading',
    title: 'Recordings — newest reading',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      const rows = page.locator('.va-library .va-row__main');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
      if (
        !(await rows
          .first()
          .waitFor({ timeout: WAIT })
          .then(
            () => true,
            () => false
          ))
      )
        throw new Skip('the library has no recording to open');
      // From 1024 px the list opens its latest recording by itself; narrower, the first row opens it.
      if (!/#recordings\/./.test(await page.evaluate(() => location.hash)))
        await rows.first().click();
      await page.locator('[data-block="reading"] .va-reading__title').waitFor({ timeout: 60_000 });
      await page.waitForLoadState('networkidle');
    },
  },
  // The timeline with the playhead in the first phrase and the pointer over the pitch lane, so the
  // contours, the current word and the cursor readout are in the picture. The shot is the screen
  // (a full-page capture drops the pointer's hover): from 640 px with the transcript's heading at the
  // top, so the transcript, the timeline and the transport fill it; on a phone with the transcript
  // scrolled up, so the timeline docks above the play bar.
  {
    surface: 'Recordings',
    name: 'recordings-timeline',
    title: 'Recordings — timeline, playhead in the first phrase, readout under the pointer',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      const rows = page.locator('.va-library .va-row__main');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
      if (
        !(await rows
          .first()
          .waitFor({ timeout: WAIT })
          .then(
            () => true,
            () => false
          ))
      )
        throw new Skip('the library has no recording to open');
      if (!/#recordings\/./.test(await page.evaluate(() => location.hash)))
        await rows.first().click();
      await page.locator('[data-block="reading"] .va-reading__title').waitFor({ timeout: 60_000 });
      await page.waitForLoadState('networkidle');
      // The transport reads the recording's length once its audio is in.
      await page.locator('.va-player__total', { hasText: /\d/ }).waitFor({ timeout: WAIT });
      const phrase = page.locator('.va-trow[data-kind="phrase"] .va-trow__time').first();
      if (!(await phrase.count())) throw new Skip('the recording has no phrase to play from');
      if (isPhone(page)) {
        await page
          .locator('#transcript-card')
          .evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
        await page.locator('#timeline-container[data-docked]').waitFor({ timeout: WAIT });
        await phrase.evaluate((node) =>
          node.scrollIntoView({ block: 'start', behavior: 'instant' })
        );
      }
      await phrase.click();
      await page
        .locator('.va-timeline__caption', { hasText: isPhone(page) ? /to/ : /^Phrase/ })
        .waitFor({ timeout: WAIT });
      if (!isPhone(page))
        await page
          .locator('#transcript-card')
          .evaluate((node) => node.scrollIntoView({ block: 'start', behavior: 'instant' }));
      // The pointer rests on a voiced point so the readout shows its Pitch and Resonance lines.
      const plot = await page.locator('#timeline-canvas').boundingBox();
      const readout = page.locator('.va-timeline__readout:not([hidden])');
      for (const share of [0.7, 0.75, 0.65, 0.8, 0.6, 0.55, 0.85, 0.4, 0.3, 0.2]) {
        await page.mouse.move(plot.x + plot.width * share, plot.y + (isPhone(page) ? 30 : 60));
        await readout.waitFor({ timeout: WAIT });
        if (/Hz|cm/.test(await readout.innerText())) break;
      }
      return 'viewport';
    },
  },
  // Correcting the words (TRANSCRIPT-EDITING.md) on the newest reading's first phrase: the row
  // open with a word added, the row saved with that word underlined, and what Whisper heard. The
  // edit lands in the gallery's copy of the data and nothing is analyzed again; every width stores
  // the same words.
  {
    surface: 'Recordings',
    name: 'recordings-edit',
    title: 'Recordings — correcting the words, a row open',
    async run(page, { origin }) {
      await addToo(await editRow(page, origin));
      return 'viewport';
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-edited',
    title: 'Recordings — corrected words underlined',
    async run(page, { origin }) {
      await saveRow(page, await addToo(await editRow(page, origin)));
      return 'viewport';
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-edit-heard',
    title: 'Recordings — what Whisper heard, on a corrected word',
    async run(page, { origin }) {
      const changed = await saveRow(page, await addToo(await editRow(page, origin)));
      await (isPhone(page) ? changed.tap() : changed.hover());
      await page.locator('.va-heard').waitFor({ timeout: WAIT });
      return 'viewport';
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-select',
    title: 'Recordings — Select, two selected',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('button', { name: 'Select', ...exact }).click();
      const rows = page.locator('.va-library .va-row__main[role="checkbox"]');
      if ((await rows.count()) < 2) throw new Skip('the library has fewer than two recordings');
      await rows.nth(0).click();
      await rows.nth(1).click();
      await page
        .getByRole('toolbar', { name: 'Selected recordings' })
        .getByText('2 selected')
        .waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-delete-prompt',
    title: 'Recordings — delete prompt for one row',
    async run(page, { origin }) {
      await open(page, origin, '#recordings');
      await page.getByRole('heading', { name: 'Recordings', level: 1 }).waitFor({ timeout: WAIT });
      const trash = page.locator('.va-library .va-row__delete').first();
      if (
        !(await trash.waitFor({ timeout: WAIT }).then(
          () => true,
          () => false
        ))
      )
        throw new Skip('the library has no recording to delete');
      await trash.click();
      await page.getByRole('dialog', { name: 'Delete this recording?' }).waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Practice',
    name: 'practice-idle',
    title: 'Practice — idle',
    async run(page, { origin }) {
      await open(page, origin, '#practice');
      await page
        .getByRole('button', { name: 'Start', ...exact })
        .first()
        .waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Practice',
    name: 'practice-take-settings',
    title: 'Practice — Take settings',
    viewport: true,
    async run(page, { origin }) {
      await open(page, origin, '#practice');
      await page.getByRole('button', { name: 'Take settings', ...exact }).click();
      await page.getByRole('dialog', { name: 'Take settings' }).waitFor({ timeout: WAIT });
    },
  },
  // A running take fills the screen with fixed parts, which a full-page picture scatters, so it is
  // shot as the screen shows it.
  {
    surface: 'Practice',
    name: 'practice-running',
    title: 'Practice — running in Guide',
    viewport: true,
    async run(page, { origin, mic }) {
      if (!mic) throw new Skip('no MIC was given, so there is no voice to capture');
      const pitch = page.locator('#practice-view .va-gauge[data-metric="pitch"] .lg-value');
      await open(page, origin, '#practice');
      await page.getByRole('button', { name: 'Take settings', ...exact }).click();
      const settings = page.getByRole('dialog', { name: 'Take settings' });
      await settings
        .getByRole('group', { name: 'Feedback', ...exact })
        .getByRole('button', { name: 'Guide', ...exact })
        .click();
      await settings.getByRole('button', { name: 'Close', ...exact }).click();
      await page
        .getByRole('button', { name: 'Start', ...exact })
        .first()
        .click();
      const transport = page.locator('#practice-view .va-transport');
      await transport.getByText('Recording', exact).waitFor({ timeout: WAIT });
      await page.waitForTimeout(PRACTICE_RUN_MS);
      if (!/\d/.test((await pitch.textContent()) ?? ''))
        throw new Error(`no pitch read after ${PRACTICE_RUN_MS / 1000} s of MIC`);
    },
  },
  {
    surface: 'Practice',
    name: 'practice-recap',
    title: 'Practice — recap after Stop',
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      const transport = page.locator('#practice-view .va-transport');
      if ((await transport.getAttribute('data-running')) === null)
        throw new Skip('no take is running to stop');
      await transport.getByRole('button', { name: 'Stop', ...exact }).click();
      await page.locator('#practice-view [data-block="summary"]').waitFor({ timeout: 60_000 });
    },
  },
  {
    surface: 'Practice',
    name: 'practice-recap-rated',
    title: 'Practice — recap rated 3 of 5, with its numbers',
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      const recap = page.locator('#practice-view [data-block="summary"]');
      if (!(await recap.isVisible())) throw new Skip('no recap is open to rate');
      await recap.getByRole('radio', { name: /^3 of 5/ }).click();
      await recap.locator('.va-recap__lane').waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Practice',
    name: 'practice-saved-analyzing',
    title: "Practice — saved, the take's analysis running",
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      const transport = page.locator('#practice-view .va-transport');
      if (!(await page.locator('#practice-view [data-block="summary"]').isVisible()))
        throw new Skip('no recap is open to save');
      await transport.getByRole('button', { name: 'Save and analyze', ...exact }).click();
      await page
        .locator('#practice-view .va-notice--progress')
        .getByText('Analyzing your take', exact)
        .waitFor({ timeout: WAIT });
    },
  },
  {
    surface: 'Recordings',
    name: 'recordings-practice-pending',
    title: 'Recordings — a Practice take still analyzing',
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      const progress = page.locator('#practice-view .va-notice--progress');
      if (!(await progress.count())) throw new Skip("the take's analysis already finished");
      await progress.getByRole('button', { name: 'Open in Recordings', ...exact }).click();
      await page.locator('.va-pending').waitFor({ timeout: WAIT });
      await page.locator('.va-pending > .va-caption').waitFor({ timeout: WAIT });
      // The screen as it is: the analysis takes seconds, and scrolling through the page first could outlast it.
      return 'viewport';
    },
  },
  {
    surface: 'Practice',
    name: 'practice-saved-ready',
    title: 'Practice — saved, the full reading ready',
    async run(page, { mic }) {
      if (!mic) throw new Skip('no MIC was given, so no take ran');
      await page.evaluate(() => {
        window.location.hash = 'practice';
      });
      const notice = page.locator('#practice-view .va-practice__notices .va-notice');
      if (!(await notice.count())) throw new Skip('no take was saved');
      await page.locator('#practice-view .va-notice--finished').waitFor({ timeout: 180_000 });
    },
  },
  {
    surface: 'Settings',
    name: 'settings',
    title: 'Settings',
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      await page.getByRole('heading', { name: 'Settings', level: 1 }).waitFor({ timeout: WAIT });
    },
  },
  ...SETTINGS_SECTIONS.map(settingsSection),
  {
    surface: 'Settings',
    name: 'settings-benchmarks',
    title: 'Settings — Benchmarks',
    async run(page, { origin }) {
      await open(page, origin, '#benchmarks');
      await page.getByRole('heading', { name: 'Benchmark Dashboard' }).waitFor({ timeout: WAIT });
    },
  },
  // A data folder with a profile chosen never opens first run on its own; Settings reopens it.
  {
    surface: 'First run',
    name: 'first-run',
    title: 'First run',
    async run(page, { origin }) {
      await open(page, origin, '#settings');
      await page.getByRole('button', { name: 'Run first-time setup again', ...exact }).click();
      await page
        .getByRole('heading', { level: 1, name: 'Choose a starting point' })
        .waitFor({ timeout: WAIT });
    },
  },
];
