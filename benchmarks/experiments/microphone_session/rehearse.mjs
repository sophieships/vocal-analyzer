/**
 * Presses the session page's buttons in Chromium, muted. rehearse.py starts it.
 *
 * With `--device file` the sound comes from Chromium's fake microphone file and Done is pressed at
 * the file's own times. Otherwise getUserMedia returns a stream that speaks the card on screen.
 */
import { mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { chromium } from '@playwright/test';

const { values } = parseArgs({
  options: {
    url: { type: 'string' },
    sound: { type: 'string' },
    cards: { type: 'string', default: '40' },
    device: { type: 'string', default: 'cards' },
    shots: { type: 'string' },
  },
});
const count = Number(values.cards);
const wav = (name) => join(values.sound, `${name}.wav`);

const args = [
  '--use-fake-ui-for-media-stream',
  '--mute-audio',
  '--autoplay-policy=no-user-gesture-required',
];
if (values.device === 'file')
  args.push(
    '--use-fake-device-for-media-stream',
    `--use-file-for-fake-audio-capture=${wav('block')}%noloop`
  );

/** Runs in the page before its own script: a microphone that speaks what it is given. */
function speakingMicrophone() {
  let context;
  let output;
  navigator.mediaDevices.getUserMedia = async () => {
    context = new AudioContext();
    output = context.createMediaStreamDestination();
    const room = context.createBuffer(1, context.sampleRate * 2, context.sampleRate);
    const samples = room.getChannelData(0);
    for (let i = 0; i < samples.length; i++) samples[i] = (Math.random() - 0.5) * 1e-3;
    const noise = new AudioBufferSourceNode(context, { buffer: room, loop: true });
    noise.connect(output);
    noise.start();
    return output.stream;
  };
  window.say = async (base64) => {
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    const buffer = await context.decodeAudioData(bytes.buffer);
    const source = new AudioBufferSourceNode(context, { buffer });
    source.connect(output);
    source.start();
    window.hush = () => source.stop();
    await new Promise((done) => (source.onended = done));
  };
}

// CHROMIUM_PATH names another Chromium when Playwright's own is not installed.
const browser = await chromium.launch({ args, executablePath: process.env.CHROMIUM_PATH });
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
const problems = [];
page.on('pageerror', (error) => problems.push(String(error)));
if (values.device !== 'file') await page.addInitScript(speakingMicrophone);
await page.goto(values.url);

const press = (name) => page.getByRole('button', { name, exact: true }).click();
const passage = () => page.locator('.passage').waitFor({ timeout: 30_000 });
const gone = () => page.locator('.passage').waitFor({ state: 'detached', timeout: 30_000 });
const base64 = (name) => readFileSync(wav(name)).toString('base64');
const say = (name) => page.evaluate((sound) => window.say(sound), base64(name));
const settle = (ms) => page.waitForTimeout(ms);
const { cards } = await (await page.request.get(`${values.url}/api/state`)).json();

/** Which card is on screen, from the progress line. */
const current = async () =>
  Number((await page.locator('#progress').textContent()).match(/Card (\d+)/)[1]);

async function start() {
  await page.getByRole('button', { name: /^Start/ }).click();
}

async function level() {
  await passage();
  await settle(300);
  await say('level');
  await settle(400);
  await press('Done');
  await gone();
}

async function readCard() {
  await passage();
  const card = cards[(await current()) - 1];
  await settle(300);
  await say(card.card);
  await settle(500);
  await press('Done');
  await gone();
  return card;
}

if (values.device === 'file') {
  const cues = JSON.parse(readFileSync(join(values.sound, 'cues.json'), 'utf8'));
  await start();
  await page.getByRole('heading', { name: 'Stay quiet' }).waitFor();
  const begun = Date.now();
  for (const at of cues.slice(0, count + 1)) {
    await settle(begun + at * 1000 - Date.now());
    await press('Done');
  }
  await settle(1000);
} else {
  await start();
  await level();
  if (values.shots) {
    mkdirSync(values.shots, { recursive: true });
    await passage();
    for (const width of [390, 1280]) {
      await page.setViewportSize({ width, height: 844 });
      await page.screenshot({ path: join(values.shots, `card-${width}.png`) });
    }
  }
  // A cough: the first card is read again.
  await passage();
  const cough = say('r01').catch(() => {});
  await settle(1500);
  await page.evaluate(() => window.hush());
  await cough;
  await press('Read this one again');
  await gone();
  await readCard();
  // The wrong card, noticed on the next one.
  await readCard();
  await passage();
  await press('Redo the last one');
  await gone();
  await readCard();
  // A reload in the middle of the third card.
  await passage();
  const cut = say('r03').catch(() => {});
  await settle(1500);
  await page.reload();
  await cut;
  await start();
  await level();
  for (let number = 3; number <= count; number++) {
    await readCard();
    if (number % 10 === 0 && number < 40) {
      await start();
      await level();
    }
  }
  await settle(1500);
}
const warning = await page.locator('#warning').textContent();
await browser.close();
if (warning) problems.push(`the page still warns: ${warning}`);
if (problems.length) {
  console.error(problems.join('\n'));
  process.exit(1);
}
