// The setup tags of saved takes, which stand for the microphone, for Pin. A take's tag comes with its
// analysis, and that can still run when Practice opens, as after a save from the recovery notice, in
// another tab or on another device.
import { application } from '../application/bootstrap';
import { listSavedSessions } from '../studio/library-data';

const ROUND_MS = 3000;
// Equal requests share one answer, so an answer can be older than the question. The first round can
// have an older list of the running analyses, and the second an older list of the saved ones; the third
// asks after both came. A round with a failed request says nothing about an analysis, so those are
// counted apart, and as many in a row end the wait.
const MAX_ROUNDS = 3;

export interface SetupTagHost {
  /** The analyses whose tag Practice needs now. */
  wanted(): string[];
  /** Tags were read. */
  changed(): void;
}

export function setupTags(host: SetupTagHost) {
  const tags = new Map<string, string | null>();
  let turn = 0;

  async function running(): Promise<Set<string> | null> {
    try {
      const { items } = await application.listActiveJobs();
      return new Set(items.map(({ id }) => id));
    } catch (error) {
      console.warn('The running analyses did not load for Pin.', error);
      return null;
    }
  }

  async function saved(): Promise<Set<string> | null> {
    try {
      const { items } = await listSavedSessions();
      // An analysis that could not be read is listed without its audio details, and is read again later.
      for (const { id, audio_info } of items)
        if (audio_info) tags.set(id, audio_info.setup_fingerprint ?? null);
      host.changed();
      return new Set(items.map(({ id }) => id));
    } catch (error) {
      console.warn(
        "The saved takes' microphones did not load, so Pin treats them as unknown.",
        error
      );
      return null;
    }
  }

  /**
   * Reads the wanted tags, in rounds while an analysis runs. It asks instead of opening an event
   * stream: a browser has about six connections to one server, and streams could take them all. An
   * analysis that is neither running nor saved has failed or was deleted. A new call takes over.
   */
  async function read(): Promise<void> {
    const mine = ++turn;
    const absent = new Map<string, number>();
    let failed = 0;
    const waiting = () =>
      mine === turn && failed < MAX_ROUNDS
        ? host.wanted().filter((id) => !tags.has(id) && (absent.get(id) ?? 0) < MAX_ROUNDS)
        : [];
    while (waiting().length) {
      const jobs = await running();
      for (const id of jobs ?? []) absent.delete(id);
      const ended = waiting().filter((id) => !jobs?.has(id));
      const listed = ended.length ? await saved() : new Set<string>();
      if (jobs && listed) {
        failed = 0;
        for (const id of ended)
          absent.set(id, listed.has(id) ? MAX_ROUNDS : (absent.get(id) ?? 0) + 1);
      } else failed += 1;
      if (waiting().length) await new Promise((resolve) => setTimeout(resolve, ROUND_MS));
    }
  }

  return {
    read,
    /** The analysis's tag, null when it has none, and undefined while it is not known. */
    get: (id: string) => tags.get(id),
  };
}
