import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Input } from '@constructive-io/ui/input';
import { Textarea } from '@constructive-io/ui/textarea';
import { Clock, ScanLine, Undo2, X } from 'lucide-react';
import { type ReactNode, type RefObject, useState } from 'react';

import { Tip } from '../shared/Tip';
import { short } from '../shared/time';
import { told } from './Loupe';
import type { Detail, Note, Span } from './types';

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

const when = (span: Span): string => (span[1] != null && span[1] > (span[0] ?? 0) ? `${short(span[0] ?? 0)} – ${short(span[1])}` : short(span[0] ?? 0));

/**
 * What is kept out of the way until asked for: the file's tags, a comment to add, everything said of it so
 * far, and what the file itself says (camera, lens, date, length).
 */
export function Details({
  detail,
  scope,
  tagInput,
  commentInput,
  onTag,
  onComment,
  onTakeBack,
  onSeek,
  onReadFile,
  onClose,
}: {
  detail: Detail | null;
  /** What a tag or a comment added now is about, in words; null for the whole file. */
  scope: string | null;
  tagInput: RefObject<HTMLInputElement | null>;
  commentInput: RefObject<HTMLTextAreaElement | null>;
  onTag(labels: string[]): void;
  onComment(text: string): Promise<boolean>;
  onTakeBack(note: Note): void;
  onSeek(span: Span): void;
  onReadFile(): void;
  onClose(): void;
}) {
  const [tag, setTag] = useState('');
  const [comment, setComment] = useState('');
  const notes = detail?.notes ?? [];
  const tags = notes.filter((note) => note.kind === 'tag' && note.sign !== -1);
  const log = notes.filter(
    (note) => note.kind !== 'metadata' && note.kind !== 'tag' && !((note.kind === 'rating' || (note.kind === 'moment' && note.value.label === 'pick')) && !note.spans[0]),
  );
  const facts = Object.entries(Object.values(detail?.metadata ?? {}).reduce<Record<string, unknown>>((all, one) => Object.assign(all, one), {}));

  const keep = async () => {
    const text = comment.trim();
    if (text && (await onComment(text))) setComment('');
  };

  return (
    <aside data-slot="details" aria-label="Tags, comments and details" className="flex w-80 max-w-full shrink-0 flex-col overflow-hidden rounded-lg border bg-card text-card-foreground max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-20 max-lg:shadow-xl">
      <div className="flex items-center justify-between gap-2 border-b px-4 py-2.5">
        <h2 className="text-sm font-semibold">Tags, comments and details</h2>
        <Tip text="Close" keys="D">
          <Button variant="ghost" size="icon-xs" aria-label="Close" onClick={onClose}>
            <X />
          </Button>
        </Tip>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-4 py-4">
        {scope && (
          <p className="rounded-md border border-dashed border-warning/70 bg-warning/10 px-2.5 py-1.5 text-xs" data-slot="details-scope">
            A tag or a comment added now is about {scope}.
          </p>
        )}
        <Section title="Tags">
          {tags.length > 0 && (
            <div className="flex flex-wrap gap-1.5" data-slot="tags">
              {tags.map((note) => (
                <Badge key={note.id} variant="secondary" className="gap-1 pe-1">
                  {note.value.label}
                  {note.box && <ScanLine className="size-3 opacity-70" aria-label="on a place in the picture" />}
                  {note.spans[0] && <Clock className="size-3 opacity-70" aria-label="on a stretch" />}
                  <Tip text="Remove this tag">
                    <button
                      type="button"
                      aria-label={`Remove the tag ${note.value.label}`}

                      onClick={() => onTakeBack(note)}
                      className="rounded-full p-0.5 outline-none hover:bg-foreground/10 focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <X className="size-3" />
                    </button>
                  </Tip>
                </Badge>
              ))}
            </div>
          )}
          <Input
            ref={tagInput}
            size="sm"
            placeholder="Add a tag, then Enter"
            aria-label="Add a tag"
            autoComplete="off"
            value={tag}
            data-slot="tag-input"
            onChange={(event) => setTag(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Escape') event.currentTarget.blur();
              if (event.key !== 'Enter') return;
              event.preventDefault();
              const labels = tag.split(',').map((one) => one.trim()).filter(Boolean);
              setTag('');
              if (labels.length) onTag(labels);
            }}
          />
        </Section>
        <Section title="Comment">
          <Textarea
            ref={commentInput}
            size="sm"
            rows={3}
            placeholder="Say something about it"
            aria-label="Comment"
            value={comment}
            data-slot="comment-input"
            onChange={(event) => setComment(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Escape') event.currentTarget.blur();
              if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
                event.preventDefault();
                void keep();
              }
            }}
          />
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">⌘ or Ctrl + Enter saves</span>
            <Button size="xs" variant="outline" disabled={!comment.trim()} onClick={() => void keep()} data-slot="comment-save">
              Save comment
            </Button>
          </div>
        </Section>
        <Section title="Said of this file">
          {log.length ? (
            <ul className="flex flex-col divide-y" data-slot="notes-log">
              {log.map((note) => {
                const first = note.spans[0];
                return (
                  <li key={note.id} className="flex items-start gap-2 py-1.5 text-sm">
                    <div className="min-w-0 flex-1">
                      <div className="break-words">
                        <span className="me-1.5 text-xs text-muted-foreground">{note.kind === 'moment' && note.value.label === 'pick' ? 'stretch' : note.kind}</span>
                        {told(note)}
                        {note.box && <ScanLine className="ms-1 inline size-3 opacity-70" aria-label="on a place in the picture" />}
                        {note.why && <span className="text-muted-foreground"> ({note.why})</span>}
                      </div>
                      <div className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
                        {first && (
                          <button type="button" className="tabular text-primary underline-offset-2 rounded-sm outline-none hover:underline focus-visible:underline focus-visible:ring-2 focus-visible:ring-ring" title="Go there" onClick={() => onSeek(first)}>
                            {when(first)}
                          </button>
                        )}
                        <span>{note.by}</span>
                      </div>
                    </div>
                    <Tip text="Take this back">
                      <Button variant="ghost" size="icon-xs" aria-label="Take this back" onClick={() => onTakeBack(note)}>
                        <Undo2 />
                      </Button>
                    </Tip>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">{detail ? 'No comments, and nothing on a stretch or a place, yet.' : ''}</p>
          )}
        </Section>
        <Section
          title="From the file"
          action={
            <Tip text="Copy the camera, lens, exposure, date and length into the notes">
              <Button variant="ghost" size="xs" onClick={onReadFile} disabled={!detail} data-slot="read-file">
                Read
              </Button>
            </Tip>
          }
        >
          {facts.length ? (
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-xs" data-slot="facts">
              {facts.map(([name, value]) => (
                <div key={name} className="contents">
                  <dt className="text-muted-foreground">{name.replaceAll('_', ' ')}</dt>
                  <dd className="break-words">{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-xs text-muted-foreground">Not read yet. Read copies the camera, lens, exposure, date and length into the notes.</p>
          )}
          {detail && <p className="font-mono text-[11px] break-all text-muted-foreground" data-slot="path">{detail.path}</p>}
        </Section>
      </div>
    </aside>
  );
}
