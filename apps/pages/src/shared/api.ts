// How a page asks the engine that serves it. The engine writes a token into the page it serves; everything
// that changes something must carry it, so no other page open in the browser can ask in this one's name.

const TOKEN = document.querySelector<HTMLMetaElement>('meta[name="media-token"]')?.content ?? '';

/** The engine said no, in words meant to be read. */
export class Refused extends Error {}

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
  fetch(query ? `${path}?${new URLSearchParams(Object.entries(query).map(([key, value]) => [key, String(value)]))}` : path).then(answer<T>);

export const post = <T>(path: string, body: unknown): Promise<T> =>
  fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': TOKEN }, body: JSON.stringify(body) }).then(answer<T>);

export const said = (error: unknown): string => (error instanceof Error ? error.message : String(error));
