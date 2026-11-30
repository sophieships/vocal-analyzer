// The browser half of the provenance parity check (ADR 0004): the report of a browser analysis
// carries the provenance block, with the input hash of the bytes the person chose.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, test } from '../fixtures.mjs';
import { ROOT } from '../release-fixture.mjs';
import { chooseFeminineReference } from '../releases.mjs';
import { SPEECH_WAV, analyze } from './studio.mjs';

const sha256 = (path) => createHash('sha256').update(readFileSync(path)).digest('hex');

// The filename and report provenance of every saved session, read from IndexedDB.
async function savedProvenance(page) {
  return page.evaluate(
    () =>
      new Promise((resolve, reject) => {
        const opening = indexedDB.open('vocal-analyzer');
        opening.onerror = () => reject(opening.error);
        opening.onsuccess = () => {
          const reading = opening.result.transaction('sessions').objectStore('sessions').getAll();
          reading.onerror = () => reject(reading.error);
          reading.onsuccess = () => {
            opening.result.close();
            resolve(
              reading.result.map((row) => ({
                filename: row.session.filename,
                provenance: row.session.result.provenance,
              }))
            );
          };
        };
      })
  );
}

test('a WAV and a FLAC upload each save a report whose provenance names the uploaded bytes', async ({
  page,
}) => {
  // The same recording encoded as FLAC by the fixture encoder the installed half also uses; the
  // browser decodes it to WAV before analysis.
  const SPEECH_FLAC = test.info().outputPath('cmu-slt-a0001.flac');
  execFileSync('uv', ['run', 'python', 'scripts/encode_flac_fixture.py', SPEECH_FLAC], {
    cwd: ROOT,
  });
  await page.goto(process.env.E2E_ORIGIN);
  // The provenance names the profile the report was analyzed under; an unchosen goal is tracking only.
  await chooseFeminineReference(page);
  await analyze(page, SPEECH_WAV);
  await analyze(page, SPEECH_FLAC);
  await expect.poll(async () => (await savedProvenance(page)).length).toBe(2);
  const saved = await savedProvenance(page);
  const wav = saved.find((row) => row.provenance.input_sha256 === sha256(SPEECH_WAV))?.provenance;
  const flac = saved.find((row) => row.provenance.input_sha256 === sha256(SPEECH_FLAC))?.provenance;
  for (const block of [wav, flac]) {
    expect(Object.keys(block).sort()).toEqual([
      'analysis_settings',
      'input_sha256',
      'method_versions',
      'profile',
      'runtime',
      'stored_sha256',
    ]);
    expect(block.runtime.kind).toBe('browser');
    expect(block.runtime.application_sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(block.runtime.runtime_manifest_sha256).toMatch(/^[0-9a-f]{64}$/);
    // Every versioned field has an explicit entry, including those at method 1.
    expect(block.method_versions.spread_hz).toBe('4');
    expect(block.profile.key).toBe('feminine_reference');
  }
  expect(wav.input_sha256).toBe(sha256(SPEECH_WAV));
  expect(wav.stored_sha256).toBeNull();
  expect(flac.input_sha256).toBe(sha256(SPEECH_FLAC));
  // The FLAC upload is analyzed as the WAV the browser decoded it to.
  expect(flac.stored_sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(flac.stored_sha256).not.toBe(flac.input_sha256);
  expect(flac.method_versions).toEqual(wav.method_versions);
});
