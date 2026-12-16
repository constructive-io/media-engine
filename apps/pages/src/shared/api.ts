// How a page asks the engine that serves it. The engine writes a token into the page it serves; everything
// that changes something must carry it, so no other page open in the browser can ask in this one's name.

const TOKEN = document.querySelector<HTMLMetaElement>('meta[name="media-token"]')?.content ?? '';

/** The engine said no, in words meant to be read. */
export class Refused extends Error {}

/** The engine did not answer at all: it was stopped, or the machine it runs on is asleep. */
export class Unreached extends Error {
  constructor() {
    super('The engine is not running, or cannot be reached.');
  }
}

// Whether the engine answered the last time it was asked. A page that has lost it says so in one place (the
// frame), and tries again on its own until it is back.
let reached = true;
const watching = new Set<() => void>();
const reach = (now: boolean): void => {
  if (reached === now) return;
  reached = now;
  for (const told of watching) told();
};
export const engine = {
  subscribe(told: () => void): () => void {
    watching.add(told);
    return () => void watching.delete(told);
  },
  reached: (): boolean => reached,
  /**
   * Ask whether the engine is there. One that was started again serves a page with another token, and this
   * page's would be refused everything: the page is loaded again, and is the new engine's.
   */
  async ask(): Promise<boolean> {
    try {
      const response = await fetch('./', { cache: 'no-store' });
      const token = /<meta name="media-token" content="([^"]*)"/.exec(await response.text())?.[1];
      if (response.ok && token && TOKEN && token !== TOKEN && !TOKEN.startsWith('{{')) {
        location.reload();
        return false;
      }
      reach(response.ok);
    } catch {
      reach(false);
    }
    return reached;
  },
};

async function asked(path: string, init?: RequestInit): Promise<Response> {
  try {
    const response = await fetch(path, init);
    reach(true);
    return response;
  } catch {
    reach(false);
    throw new Unreached();
  }
}

async function answer<T>(response: Response): Promise<T> {
  let told: unknown = null;
  try {
    told = await response.json();
  } catch {
    /* not JSON: said below */
  }
  const error = (told as { error?: string } | null)?.error;
  if (!response.ok || error) throw new Refused(error ?? `${response.status} ${response.statusText}`);
  return told as T;
}

export const get = <T>(path: string, query?: Record<string, string | number>): Promise<T> =>
  asked(query ? `${path}?${new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)]))}` : path).then(answer<T>);

export const post = <T>(path: string, body: unknown): Promise<T> =>
  asked(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': TOKEN }, body: JSON.stringify(body) }).then(answer<T>);

export const said = (error: unknown): string => (error instanceof Error ? error.message : String(error));
