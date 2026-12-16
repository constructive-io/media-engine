import type { ComponentProps } from 'react';

import { PathField as Field } from '../shared/card';
import { usePage } from './state';

export { ActionCard as Card, Assurances, FileList, FromTo, Left, MovesFiles, Path, usable, usePreview } from '../shared/card';

/** What a card says when it has done its work: the page asks again what there is, and says this in a message. */
export type Done = { message: string; description?: string; problems?: string[]; reveal?: { photo: string } | { path: string }; undo?: string | null; };

/** Where files go, or which file is meant, as this page asks the engine of it. */
export function PathField({ file = false, must = false, placeholder, ...props }: Omit<ComponentProps<typeof Field>, 'chooser' | 'asking'>) {
  const page = usePage();
  return (
    <Field
      {...props}
      file={file}
      must={must}
      chooser={page.summary.chooser}
      asking={{ for: file ? 'file' : 'folder', must }}
      placeholder={placeholder ?? (file ? '~/Documents/photographs.jsonl' : '~/Pictures/Sorted')}
    />
  );
}
