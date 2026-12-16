import { useRef } from 'react';

/**
 * How many times a value has changed while the same thing was shown: 0 until it does. What marks a change with
 * a movement (a tick landing on a thumbnail) asks this, so nothing moves just because it came into sight.
 * `of` is what the value is of; another thing shown starts the count again.
 */
export function useChanged<T>(value: T, of: unknown = null): number {
  const was = useRef({ value, of, times: 0 });
  if (was.current.of !== of) was.current = { value, of, times: 0 };
  else if (was.current.value !== value) was.current = { value, of, times: was.current.times + 1 };
  return was.current.times;
}
