import assert from 'node:assert/strict';
import test from 'node:test';
import { createHttpApplication } from '../../web/app/application/http';

function fakeSocket() {
  const sent: (string | ArrayBuffer)[] = [];
  const socket = {
    readyState: 1,
    binaryType: '',
    onopen: null as ((event: Event) => void) | null,
    onmessage: null as ((event: MessageEvent) => void) | null,
    onerror: null,
    onclose: null,
    send(data: string | ArrayBuffer) {
      sent.push(data);
    },
    close() {
      this.readyState = 3;
    },
  };
  return { socket, sent };
}

function application(
  origin: string,
  socket: unknown,
  opened: { url?: string; protocols?: string[] }
) {
  return createHttpApplication({
    fetch: async () => new Response('{}'),
    eventSource: () => new EventTarget() as EventSource,
    webSocket(url, protocols) {
      opened.url = url;
      opened.protocols = protocols;
      return socket as WebSocket;
    },
    origin,
    authKey: () => null,
    authError: () => null,
  });
}

function packet(index: number) {
  return {
    packet_index: index,
    timestamp_s: index * 0.1,
    input: { sample_count: 1600, duration_s: 0.1, rms: 0.1, peak: 0.2, clipping_fraction: 0 },
    frame: { timestamp_s: index * 0.1, duration_s: 0.1, voiced: true, confidence: 'high' },
  };
}

test('the live socket connects to the page origin over ws without auth protocols', () => {
  const { socket } = fakeSocket();
  const opened: { url?: string; protocols?: string[] } = {};
  application('http://localhost:8642', socket, opened).startLive(
    { schema_version: 'realtime-config-v1', model: 'small' },
    () => {}
  );
  assert.equal(opened.url, 'ws://localhost:8642/api/v1/realtime/ws');
  assert.deepEqual(opened.protocols, []);
});

test('a packet batch reaches the listener as one packet event per packet, in order', () => {
  const { socket } = fakeSocket();
  const events: { type: string; packet?: { packet_index: number } }[] = [];
  application('http://localhost:8642', socket, {}).startLive(
    { schema_version: 'realtime-config-v1', model: 'small' },
    (event) => events.push(event as (typeof events)[number])
  );
  socket.onopen!(new Event('open'));
  socket.onmessage!(
    new MessageEvent('message', {
      data: JSON.stringify({ type: 'packet_batch', packets: [packet(0), packet(1), packet(2)] }),
    })
  );
  socket.onmessage!(
    new MessageEvent('message', { data: JSON.stringify({ type: 'packet', packet: packet(3) }) })
  );
  assert.deepEqual(
    events.map((event) => [event.type, event.packet?.packet_index]),
    [
      ['packet', 0],
      ['packet', 1],
      ['packet', 2],
      ['packet', 3],
    ]
  );
});

test('an interrupted frame reaches the listener as an interrupted event, and the socket stays open for stopped', () => {
  const { socket } = fakeSocket();
  const events: unknown[] = [];
  application('http://localhost:8642', socket, {}).startLive(
    { schema_version: 'realtime-config-v1', model: 'small' },
    (event) => events.push(event)
  );
  socket.onopen!(new Event('open'));
  const error = {
    code: 'realtime_audio_invalid',
    message: 'Live analysis stopped: analyzer exploded.',
  };
  socket.onmessage!(
    new MessageEvent('message', { data: JSON.stringify({ type: 'interrupted', error }) })
  );
  socket.onmessage!(
    new MessageEvent('message', {
      data: JSON.stringify({
        type: 'stopped',
        job_id: 'job-7',
        held: true,
        reason: 'analysis_failed',
      }),
    })
  );
  assert.deepEqual(events, [
    {
      type: 'interrupted',
      error: {
        code: 'realtime_audio_invalid',
        message: 'Live analysis stopped: analyzer exploded.',
      },
    },
    { type: 'stopped', jobId: 'job-7' },
  ]);
});

test('a message that is not a JSON object ends the live session with a clear error', () => {
  for (const data of ['null', '5', '"stopped"', '[]', '{']) {
    const { socket } = fakeSocket();
    const events: unknown[] = [];
    application('http://localhost:8642', socket, {}).startLive(
      { schema_version: 'realtime-config-v1', model: 'small' },
      (event) => events.push(event)
    );
    socket.onmessage!(new MessageEvent('message', { data }));
    assert.deepEqual(
      events,
      [
        {
          type: 'error',
          error: {
            code: 'CONTRACT_INVALID',
            message: 'Realtime server sent an invalid message.',
          },
        },
      ],
      data
    );
    assert.equal(socket.readyState, 3, data);
  }
});
