// Times as the scripts write them and as a person reads them.

/** Seconds as a script writes them: `4`, `12.5`, `1:02.25`. */
export function clock(t: number | null | undefined): string {
  if (t == null) return '';
  const ms = Math.round(t * 1000);
  const m = Math.floor(ms / 60000);
  const s = (ms % 60000) / 1000;
  const told = m ? `${m}:${s < 10 ? '0' : ''}${s.toFixed(3)}` : s.toFixed(3);
  return told.replace(/0+$/, '').replace(/\.$/, '');
}

/** A place in something played: `0:07.5`. */
export function short(t: number): string {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(1)}`;
}

/** What a person typed as a time, in seconds; NaN when it is not one. */
export function seconds(typed: string): number {
  const parts = typed.trim().split(':');
  if (!parts.length || parts.some((part) => !/^\d*\.?\d+$|^\d+\.$/.test(part.trim()))) return NaN;
  return parts.reduce((total, part) => total * 60 + parseFloat(part), 0);
}

/** A number as a HUD shows it: two places, a real minus sign, no `-0`. */
export function signed(value: number, places = 2): string {
  const told = (Math.round(value * 10 ** places) / 10 ** places || 0).toFixed(places).replace(/\.?0+$/, '');
  return told.startsWith('-') ? `−${told.slice(1)}` : told;
}
