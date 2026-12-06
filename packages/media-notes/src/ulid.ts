/**
 * Note ids: ULIDs, 26 letters and digits that sort by when they were made. Two made in the same millisecond count
 * up from the first, so one writer's ids sort in the order it made them.
 */

const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
let lastMs = -1;
let lastRandom = 0n;

function encode(value: bigint, length: number): string {
  let out = '';
  for (let n = 0; n < length; n++) {
    out = ALPHABET[Number(value & 31n)] + out;
    value >>= 5n;
  }
  return out;
}

function random80(): bigint {
  const bytes = new Uint8Array(10);
  const crypto = (globalThis as { crypto?: { getRandomValues(a: Uint8Array): Uint8Array } }).crypto;
  if (crypto) crypto.getRandomValues(bytes);
  else for (let n = 0; n < 10; n++) bytes[n] = Math.floor(Math.random() * 256);
  return bytes.reduce((sum, byte) => (sum << 8n) | BigInt(byte), 0n);
}

/** A new ULID, now (or at `atMs` milliseconds since 1970). */
export function newId(atMs?: number): string {
  let ms = atMs ?? Date.now();
  let random: bigint;
  if (atMs === undefined && ms <= lastMs) {
    ms = lastMs;
    random = (lastRandom + 1n) & ((1n << 80n) - 1n);
  } else {
    random = random80();
  }
  if (atMs === undefined) {
    lastMs = ms;
    lastRandom = random;
  }
  return encode(BigInt(ms), 10) + encode(random, 16);
}

/** The milliseconds since 1970 a ULID was made at. */
export function idTime(id: string): number {
  let value = 0;
  for (const letter of id.slice(0, 10)) value = value * 32 + ALPHABET.indexOf(letter);
  return value;
}
