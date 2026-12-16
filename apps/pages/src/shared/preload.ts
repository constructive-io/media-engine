// Pictures made ready before they are asked for, so the one after the one shown is there the moment the
// arrow key is pressed: fetched, and decoded, while the person is still looking at this one.
//
// The engine tells the browser to keep nothing of what it serves, so a picture asked for twice is read twice.
// What is made ready here is held in this page's memory only (a few pictures, the oldest let go), and is gone
// with the page.

type Held = { url: string; image: HTMLImageElement };

const KEEP = 6;
const held = new Map<string, Held>();
const coming = new Map<string, AbortController>();

function letGoOldest(): void {
  while (held.size > KEEP) {
    const [address, one] = held.entries().next().value as [string, Held];
    held.delete(address);
    URL.revokeObjectURL(one.url);
  }
}

/** Make the picture at an address ready. Asking again for one that is ready, or on its way, costs nothing. */
export function preload(address: string): void {
  if (held.has(address) || coming.has(address)) return;
  const stop = new AbortController();
  coming.set(address, stop);
  fetch(address, { signal: stop.signal })
    .then((response) => (response.ok ? response.blob() : Promise.reject(new Error('no picture'))))
    .then(async (blob) => {
      const url = URL.createObjectURL(blob);
      const image = new Image();
      image.decoding = 'async';
      image.src = url;
      try {
        await image.decode();
      } catch {
        URL.revokeObjectURL(url);
        return; // not a picture this browser shows: the page asks for it itself, and says so
      }
      held.set(address, { url, image });
      letGoOldest();
    })
    .catch(() => undefined)
    .finally(() => coming.delete(address));
}

/** Only these are wanted now: what is still on its way for any other address is given up. */
export function preloadOnly(addresses: string[]): void {
  for (const [address, stop] of coming) if (!addresses.includes(address)) stop.abort();
  for (const address of addresses) preload(address);
}

/** Where a picture that was made ready is, to show at once; null when it was not. */
export function ready(address: string): string | null {
  const one = held.get(address);
  if (!one) return null;
  // shown: the last to be let go
  held.delete(address);
  held.set(address, one);
  return one.url;
}
