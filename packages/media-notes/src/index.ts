/**
 * media-notes/1: read, check and reason over the notes file beside a picture, a recording or a video. No
 * dependencies, no file system: give it the JSON.
 *
 *   import { parse, view, flowBack } from 'media-notes';
 *   const file = parse(JSON.parse(text));
 *   const now = view(file, { kinds: ['speaker'] });
 */

export * from './types';
export { NotesError, parse, checkNote, warnings, ULID, HASH } from './model';
export { newId, idTime } from './ulid';
export { view, viewJson, dropped, key, claim, canonical, author, byPerson, KEYS } from './view';
export type { View, Standing, Disagreement, Interval, ViewOptions } from './view';
export { seconds, span, clock, toMember, toGroup, memberNotes, outToSrc, timeToSrc, frameAt, whereToSrc } from './clocks';
export { flowBack, SAME, CONVERTED, ROLES, PAIR_SURE } from './flow';
export type { Flowed } from './flow';
export { beside, mediaFor, conflictedOriginal, isNotesFile, groupFile, inStore } from './paths';
