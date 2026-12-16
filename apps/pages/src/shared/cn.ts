/** Class names put together, the ones that are not said left out. */
export const cn = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(' ');
