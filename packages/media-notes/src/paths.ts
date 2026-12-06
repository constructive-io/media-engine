/**
 * Where a notes file is, as names: no file system is touched, so these work in a browser too.
 *
 * - Beside the file: `talk.mp4` → `talk.mp4.media-notes.json`.
 * - A group: `NAME.KIND.media-notes.json` (`panel.take.media-notes.json`).
 * - The engine's store, by hash: `notes/9f/qh1-9f2c….media-notes.json` under the engine's home.
 * - A sync service's conflicted copy belongs to the file named without its parenthesis.
 */

import { SUFFIX } from './types';

const CONFLICT = / \([^()]*conflicted copy[^()]*\)/gi;

const split = (path: string): [string, string] => {
  const cut = path.lastIndexOf('/');
  return cut < 0 ? ['', path] : [path.slice(0, cut + 1), path.slice(cut + 1)];
};

export const beside = (media: string): string => media + SUFFIX;

export function mediaFor(notesFile: string): string {
  if (!notesFile.endsWith(SUFFIX)) throw new Error(`${notesFile} is not a notes file`);
  return notesFile.slice(0, -SUFFIX.length);
}

/** The notes file a conflicted copy is a copy of, or undefined when it is not one. */
export function conflictedOriginal(path: string): string | undefined {
  const [folder, name] = split(path);
  if (!name.toLowerCase().includes('conflicted copy')) return undefined;
  const plain = name.replace(CONFLICT, '');
  if (plain === name || !plain.endsWith(SUFFIX)) return undefined;
  return folder + plain;
}

export const isNotesFile = (path: string): boolean => path.endsWith(SUFFIX) && conflictedOriginal(path) === undefined;

export const groupFile = (name: string, kind: string, folder = ''): string =>
  `${folder && !folder.endsWith('/') ? folder + '/' : folder}${name}.${kind}${SUFFIX}`;

/** Where the engine's store keeps the notes of the file with this hash, under its home. */
export function inStore(hash: string, home = '~/.constructive-media'): string {
  const cut = hash.indexOf(':');
  const scheme = hash.slice(0, cut);
  const digest = hash.slice(cut + 1);
  return `${home}/notes/${digest.slice(0, 2)}/${scheme}-${digest}${SUFFIX}`;
}
