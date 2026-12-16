// How the pages put numbers into words.

/** A number with the word for what it counts: `1 file`, `2 files`, `3 copies`. */
export const count = (n: number, one: string, many = `${one}s`): string => `${n.toLocaleString()} ${n === 1 ? one : many}`;
