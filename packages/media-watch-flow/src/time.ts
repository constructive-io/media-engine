/** A moment as the place's clock shows it, e.g. "2026-12-12 16:01:07 PST". */
export function local(at: number, timezone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    second: '2-digit', hour12: false, timeZoneName: 'short'
  }).formatToParts(new Date(at * 1000));
  const get = (t: string) => parts.find(p => p.type === t)?.value ?? '';
  const hour = get('hour') === '24' ? '00' : get('hour');
  return `${get('year')}-${get('month')}-${get('day')} ${hour}:${get('minute')}:${get('second')} ${get('timeZoneName')}`;
}

/** Minutes since local midnight. */
export function minuteOfDay(at: number, timezone: string): number {
  const [h, m] = local(at, timezone).split(' ')[1].split(':').map(Number);
  return h * 60 + m;
}

export const isoOf = (at: number): string => new Date(at * 1000).toISOString();

/** Seconds since 1970 from a number, a numeric string or an ISO date. */
export function unixOf(value: unknown): number {
  if (typeof value === 'number') return value;
  if (typeof value === 'string' && /^\d+(\.\d+)?$/.test(value)) return Number(value);
  const t = Date.parse(String(value));
  if (Number.isNaN(t)) throw new Error(`cannot read ${String(value)} as a time`);
  return t / 1000;
}
