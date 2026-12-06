/**
 * Clocks and frames: a note's time and place carried from one file to another.
 *
 * - A group's clock: a member's time 0 is at `offset` in the group's, so group time t is the member's t - offset.
 * - An output's clock: `origin.from[].spans` pair a stretch of the output with the stretch of a source it shows.
 * - An output's frame: `origin.from[].frame` is the part of the source picture the output shows.
 *
 * Mapped times are rounded to the millisecond and places to a millionth.
 */

import { Box, FrameKey, Note, NotesFile, Member, Source, Span, Where } from './types';

/** Pieces of a source one after the other, the second starting within this many seconds of the first's end, are one stretch. */
export const NEAR = 3;
export const ms = (value: number): number => Math.round(value * 1000) / 1000;
export const frac = (value: number): number => Math.round(value * 1e6) / 1e6;

/** `1:02:03.5`, `2:10`, `75` or `75.5s` as seconds. */
export function seconds(text: string): number {
  const said = text.trim().replace(/s$/, '');
  if (!/^\d+(?::\d{1,2}){0,2}(?:\.\d+)?$/.test(said)) throw new Error(`'${text}' is not a time: write 75, 1:15 or 1:01:15.5`);
  return said.split(':').reduce((total, part) => total * 60 + parseFloat(part), 0);
}

/** `1:00-2:10` (a stretch) or `1:00` (an instant) as [start, end]. */
export function span(text: string): Span {
  if (text.includes('-')) {
    const [start, end] = text.split('-', 2);
    const got: Span = [seconds(start), seconds(end)];
    if (got[0] > got[1]) throw new Error(`'${text}' ends before it starts`);
    return got;
  }
  const at = seconds(text);
  return [at, at];
}

/** Seconds as `M:SS.s`, or `H:MM:SS.s` past the hour. */
export function clock(value: number): string {
  const sign = value < 0 ? '-' : '';
  value = Math.abs(value);
  let hours = Math.floor(value / 3600);
  let minutes = Math.floor((value % 3600) / 60);
  let tenths = (value % 60).toFixed(1).padStart(4, '0');
  if (tenths === '60.0') {
    minutes += 1;
    tenths = '00.0';
    if (minutes === 60) {
      hours += 1;
      minutes = 0;
    }
  }
  return hours ? `${sign}${hours}:${String(minutes).padStart(2, '0')}:${tenths}` : `${sign}${minutes}:${tenths}`;
}

export const toMember = (when: Span | undefined, offset: number): Span | undefined =>
  when ? [ms(when[0] - offset), ms(when[1] - offset)] : undefined;
export const toGroup = (when: Span | undefined, offset: number): Span | undefined =>
  when ? [ms(when[0] + offset), ms(when[1] + offset)] : undefined;

/** A group's notes as one member sees them: in its clock, and only those about its camera when they name one. */
export function memberNotes(group: NotesFile, member: Member): Note[] {
  const offset = member.offset ?? 0;
  const out: Note[] = [];
  for (const note of group.notes) {
    let where = note.where;
    if (where?.camera) {
      if (where.camera !== member.hash) continue;
      const { camera, ...rest } = where;
      void camera;
      where = rest as Where;
    }
    let when = toMember(note.when, offset);
    if (when && when[1] < 0) continue;
    if (when && when[0] < 0) when = [0, when[1]];
    const copy: Note = { ...note };
    if (when) copy.when = when;
    else delete copy.when;
    if (where) copy.where = where;
    else delete copy.where;
    out.push(copy);
  }
  return out;
}

const pairs = (source: Source): [Span, Span][] =>
  (source.spans ?? []).map((one) => [[one.out[0], one.out[1]], [one.src[0], one.src[1]]]);

function across(t: number, out: Span, src: Span): number {
  const length = out[1] - out[0];
  const scale = length > 0 ? (src[1] - src[0]) / length : 1;
  return src[0] + (t - out[0]) * scale;
}

/** The stretches of a source a span of the output shows, joined where they run on or are within NEAR seconds; undefined with no spans. */
export function outToSrc(when: Span | undefined, source: Source): Span[] | undefined {
  const all = pairs(source);
  if (!all.length) return undefined;
  const lastEnd = Math.max(...all.map(([out]) => out[1]));
  let pieces: Span[] = [];
  for (const [out, src] of all) {
    let got: Span;
    if (!when) got = src;
    else if (when[0] === when[1]) {
      const t = when[0];
      if (!((out[0] <= t && t < out[1]) || (t === out[1] && t === lastEnd) || (out[0] === out[1] && out[0] === t))) continue;
      const mapped = across(t, out, src);
      got = [mapped, mapped];
    } else {
      const start = Math.max(when[0], out[0]);
      const end = Math.min(when[1], out[1]);
      if (start >= end) continue;
      got = [across(start, out, src), across(end, out, src)];
    }
    pieces.push([ms(got[0]), ms(got[1])]);
  }
  if (when && when[0] === when[1]) pieces = pieces.slice(0, 1);
  const joined: Span[] = [];
  for (const piece of pieces) {
    const last = joined[joined.length - 1];
    if (last && piece[0] !== piece[1] && last[0] <= piece[0] && piece[0] <= last[1] + NEAR) last[1] = Math.max(last[1], piece[1]);
    else joined.push(piece);
  }
  return joined;
}

/** One output time in a source's clock, carried past the nearest span's ends when outside every span. */
export function timeToSrc(t: number, source: Source): number | undefined {
  const all = pairs(source);
  if (!all.length) return undefined;
  for (const [out, src] of all) if (out[0] <= t && t <= out[1]) return ms(across(t, out, src));
  let nearest = all[0];
  const distance = ([out]: [Span, Span]): number => Math.min(Math.abs(t - out[0]), Math.abs(t - out[1]));
  for (const one of all) if (distance(one) < distance(nearest)) nearest = one;
  return ms(across(t, nearest[0], nearest[1]));
}

/** The part of the source picture the output shows at output time t. */
export function frameAt(source: Source, t: number | undefined): Box {
  const frame = source.frame;
  if (!frame || !frame.length) return [0, 0, 1, 1];
  if (typeof frame[0] === 'number') return frame as Box;
  const keys = frame as FrameKey[];
  if (t === undefined || t <= keys[0].out) return keys[0].box;
  if (t >= keys[keys.length - 1].out) return keys[keys.length - 1].box;
  for (let n = 0; n + 1 < keys.length; n++) {
    const before = keys[n];
    const after = keys[n + 1];
    if (before.out <= t && t <= after.out) {
      const length = after.out - before.out;
      const share = length > 0 ? (t - before.out) / length : 0;
      return before.box.map((a, i) => a + (after.box[i] - a) * share) as Box;
    }
  }
  return keys[keys.length - 1].box;
}

export const boxToSrc = ([x, y, w, h]: Box, [fx, fy, fw, fh]: Box): Box => [
  frac(fx + x * fw),
  frac(fy + y * fh),
  frac(w * fw),
  frac(h * fh)
];

/** A place in the output's picture, in a source's; undefined for one that cannot be carried (a face). */
export function whereToSrc(where: Where | undefined, source: Source, at: number | undefined): Where | undefined {
  if (!where) return undefined;
  if (where.box) return { box: boxToSrc(where.box, frameAt(source, at)) };
  if (where.point) {
    const [fx, fy, fw, fh] = frameAt(source, at);
    return { point: [frac(fx + where.point[0] * fw), frac(fy + where.point[1] * fh)] };
  }
  if (where.track) {
    return {
      track: where.track.map((key) => ({
        t: timeToSrc(key.t, source) ?? key.t,
        box: boxToSrc(key.box, frameAt(source, key.t))
      }))
    };
  }
  if (where.crop) return { crop: { aspect: where.crop.aspect, box: boxToSrc(where.crop.box, frameAt(source, at)) } };
  return undefined;
}

export const middle = (when: Span | undefined): number | undefined => (when ? (when[0] + when[1]) / 2 : undefined);
