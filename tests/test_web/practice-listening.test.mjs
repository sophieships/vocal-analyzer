import assert from 'node:assert/strict';
import test from 'node:test';
import { setHash } from '../web_golden/studio_app_harness.mjs';
import { matchingGains } from '../../web/app/practice/listening-audio.ts';
import { boot, deferred, drain } from './practice-registry-fixture.mjs';

const buffer = (...channels) => ({
  length: channels[0].length,
  numberOfChannels: channels.length,
  getChannelData: (i) => channels[i],
});

test('match all channels without boosting or clipping either clip', () => {
  const [a, b] = matchingGains([buffer([1, 0, 0, 0]), buffer([0, 0], [1, 1])]);
  assert.equal(a, 0.98);
  assert.ok(Math.abs(a * 0.5 - b * Math.SQRT1_2) < 1e-8);
  assert.equal(matchingGains([buffer([0.001]), buffer([1])]), null);
  assert.equal(matchingGains([buffer([0]), buffer([1])]), null);
  assert.equal(matchingGains([buffer([NaN]), buffer([1])]), null);
});

async function trial(t, random) {
  const c = await boot(t);
  c.M.application.listPracticeRecords = async () => ({
    items: [{ id: 'old', session_id: 'saved', timestamp: '2026-01-01' }],
  });
  c.M.application.sessionAudio = async (id) => {
    assert.equal(id, 'saved');
    return {
      url: 'blob:old',
      release() {
        c.released = true;
      },
    };
  };
  await c.activate();
  await c.pick('carryover-prompt');
  await c.start();
  c.window.Math.random = () => random;
  await c.stop('new');
  const { ui } = c.hooks;
  const find = (label) =>
    [...ui.recapPanel.querySelectorAll('button')].find((b) => b.textContent === label);
  c.window.fetch = async (url) => ({ ok: true, arrayBuffer: async () => url });
  return { c, ui, find };
}

for (const random of [0.1, 0.9]) {
  test(
    'Blind order, matched gains and a locked choice before the rating, draw ' + random,
    async (t) => {
      const { c, ui, find } = await trial(t, random);
      const plays = [];
      c.window.AudioContext = class {
        async decodeAudioData(url) {
          return buffer([url === 'blob:old' ? 0.5 : 0.25]);
        }
        createBufferSource() {
          return {
            connect(volume) {
              this.level = volume.gain.value;
              return volume;
            },
            start() {
              plays.push(this.level);
              this.onended();
            },
          };
        }
        createGain() {
          return { gain: {}, connect() {} };
        }
        async resume() {}
        async close() {
          c.closed = true;
        }
      };
      await c.click(find('Compare by ear'));
      assert.equal(ui.ratingBlock.style.display, 'none');
      assert.equal(ui.recapPlayer.root.hidden, true);
      const choice = find('Clip A');
      assert.equal(choice.disabled, true);
      await c.click(find('Play Clip A'));
      assert.equal(choice.disabled, true);
      await c.click(find('Play Clip B'));
      assert.deepEqual(plays, random < 0.5 ? [0.5, 1] : [1, 0.5]);
      assert.doesNotMatch(ui.recapPanel.textContent, /was your reference/);
      const other = find('Clip B');
      await c.click(choice);
      await c.click(other);
      assert.equal(c.closed && c.released, true);
      assert.match(ui.recapPanel.textContent, /You chose “Clip A”/);
      assert.match(
        ui.recapPanel.textContent,
        random < 0.5 ? /Clip A was your reference/ : /Clip B was your reference/
      );
      assert.equal(ui.numbersBlock.isConnected, false);
      await c.click(ui.ratingRadios[2]);
      assert.equal(ui.numbersBlock.isConnected, true);
      assert.equal(find('Compare by ear'), undefined);
      await c.discard();
      await c.start();
      await c.stop('again');
      assert.doesNotMatch(ui.recapPanel.textContent, /was your reference/);
      await c.click(ui.skipRatingBtn);
      assert.equal(find('Compare by ear'), undefined);
    }
  );
}

test('decode failure keeps both clips blind at original levels', async (t) => {
  const { c, ui, find } = await trial(t, 0.9);
  c.window.AudioContext = class {
    async decodeAudioData() {
      throw new Error('decode failed');
    }
    async close() {}
  };
  c.window.Audio = class {
    async play() {
      this.onended();
    }
    pause() {}
    removeAttribute() {}
  };
  await c.click(find('Compare by ear'));
  assert.match(ui.recapPanel.textContent, /Volume may differ/);
  for (const label of ['Play Clip B', 'Play Clip A', 'About the same']) await c.click(find(label));
  assert.match(ui.recapPanel.textContent, /You chose “About the same”/);
});

test('late reference audio is released after Skip without opening a trial', async (t) => {
  const { c, ui, find } = await trial(t, 0.2);
  const pending = deferred();
  c.M.application.sessionAudio = () => pending.promise;
  await c.click(find('Compare by ear'));
  await c.click(find('Skip comparison'));
  pending.resolve({
    release() {
      c.released = true;
    },
  });
  await drain();
  assert.equal(c.released, true);
  assert.equal(find('Play Clip A'), undefined);
  assert.equal(ui.ratingBlock.style.display, '');
  assert.equal(ui.numbersBlock.isConnected, false);
});

test('leaving pauses the player, preserves an offer and stops an active trial', async (t) => {
  const { c, ui, find } = await trial(t, 0.2);
  const audio = ui.recapPlayer.audio;
  let paused = false;
  Object.defineProperty(audio, 'paused', { get: () => paused });
  audio.pause = () => {
    paused = true;
  };
  await setHash(c.window, 'progress');
  assert.equal(paused, true);
  await c.activate();
  let stopped = false;
  c.window.Audio = class {
    async play() {}
    pause() {
      stopped = true;
    }
    removeAttribute() {}
  };
  await c.click(find('Compare by ear'));
  await c.click(find('Play Clip A'));
  await setHash(c.window, 'progress');
  assert.equal(stopped && c.released, true);
});
