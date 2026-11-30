export function httpEnvironment(fetcher: typeof fetch = async () => new Response('{}')) {
  return {
    fetch: fetcher,
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => {
      throw new Error('Unexpected socket');
    },
    origin: 'http://localhost:8642',
    authKey: () => null,
    authError: (status: number) => (status === 403 ? 'Update your access key in Settings.' : null),
  };
}
