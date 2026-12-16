import { useState } from 'react';

/**
 * A picture's own colours, soft and dim, behind it: the room beside a picture that does not fill the stage
 * takes after the picture, and is not two black bars. It is the small copy of the picture, blurred, so it costs
 * nothing to draw; with no small copy there is the stage's own tone. Put it first inside a `stage`.
 */
export function Backdrop({ src }: { src: string | null }) {
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) return null;
  return (
    <img
      alt=""
      aria-hidden
      draggable={false}
      src={src}
      onError={() => setFailed(src)}
      data-slot="backdrop"
      className="pointer-events-none absolute inset-0 h-full w-full scale-125 object-cover opacity-30 blur-3xl dark:opacity-30 dark:saturate-150"
    />
  );
}
