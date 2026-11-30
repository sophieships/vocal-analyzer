import assert from 'node:assert/strict';
import test from 'node:test';
import { isLoopbackHost } from '../../web/app/microphone-access';

test('localhost, a .localhost name, a 127.x.x.x address and [::1] reach this computer', () => {
  for (const host of ['localhost', 'vocal.localhost', '127.0.0.1', '127.0.0.2', '[::1]'])
    assert.equal(isLoopbackHost(host), true, host);
});

test('a tailnet name, a LAN address and look-alikes reach another computer', () => {
  for (const host of [
    'studio-mac.tail1234.ts.net',
    '192.168.1.5',
    'localhost.example.com',
    '127.0.0.1.example.com',
    '::1',
  ]) {
    assert.equal(isLoopbackHost(host), false, host);
  }
});
