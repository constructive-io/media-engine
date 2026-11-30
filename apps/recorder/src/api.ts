// What the page asks of `media record`.

export type Consent = { by?: string; kind?: string; on?: string; note?: string };
export type LibraryVoice = { persona: string; name?: string; emotion?: string; reference?: string; consent?: Consent };
export type Take = { persona: string; emotion: string; file: string; bytes: number; at: string };
export type Library = { library: string; name?: string; voices: LibraryVoice[]; takes: Take[] };
export type Clipped = {
  persona: string;
  emotion: string;
  clip: string;
  words?: string;
  heard?: boolean;
  replaced?: boolean;
  from?: number | null;
  to?: number | null;
  is?: { seconds?: number };
  cleaned?: { steps: string[]; gained: number; voice_lost: number } | null;
  notes: string[];
  problems: string[];
};

async function answer<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let said = `${response.status} ${response.statusText}`;
    try {
      said = (await response.json()).error ?? said;
    } catch {
      /* not JSON */
    }
    throw new Error(said);
  }
  return response.json() as Promise<T>;
}

export const api = {
  library: () => fetch('/api/library').then(answer<Library>),
  keep: (persona: string, emotion: string, take: Blob) =>
    fetch(`/api/takes?${new URLSearchParams({ persona, emotion })}`, { method: 'POST', body: take, headers: { 'content-type': 'audio/wav' } }).then(
      answer<{ file: string }>,
    ),
  throwAway: (file: string) => fetch(`/api/takes?${new URLSearchParams({ file })}`, { method: 'DELETE' }).then(answer<{ ok: true }>),
  file: (file: string) => `/api/file?${new URLSearchParams({ file })}`,
  clip: (asked: { persona: string; emotion: string; take: string; by: string; kind: string; on?: string; name?: string; note?: string }) =>
    fetch('/api/clip', { method: 'POST', body: JSON.stringify(asked), headers: { 'content-type': 'application/json' } }).then(answer<Clipped>),
  hear: async (persona: string, emotion: string, text: string): Promise<Blob> => {
    const response = await fetch('/api/hear', {
      method: 'POST',
      body: JSON.stringify({ persona, emotion, text }),
      headers: { 'content-type': 'application/json' },
    });
    if (!response.ok) await answer(response);
    return response.blob();
  },
};
