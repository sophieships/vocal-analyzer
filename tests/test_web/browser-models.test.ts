import assert from 'node:assert/strict';
import test from 'node:test';
import { sha256 } from '../../web/app/storage/blobs';
import { saved, setup } from './browser-store-fixture';

test('model hash validation and deletion preserve saved recordings', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  const model = new Blob(['model']);
  await assert.rejects(
    store.putModel({ id: 'speaker', version: '1', sha256: '0'.repeat(64) }, model),
    { code: 'MODEL_CHECKSUM' }
  );
  await store.putModel({ id: 'speaker', version: '1', sha256: await sha256(model) }, model);
  assert.equal(await (await store.getModel('speaker')).blob.text(), 'model');
  await store.deleteModel('speaker');
  assert.equal(blobs.files.size, 1);
  assert.equal(await (await store.sessionAudio('one')).text(), 'recording');
  store.close();
});
