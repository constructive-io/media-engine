import type { MediaStore } from './store';
import type { SourceSpec } from './types';

/**
 * A ticket is one thing to look at, from one source, of one kind. The kind decides which pipeline
 * (an FBP graph) handles it. Today's inbox is the ticket table; a Constructive job queue can take its place.
 */
export interface Ticket {
  key: string;
  source: string;
  /** What to do with it: `security` is triaged and maybe escalated; other kinds name their own graph. */
  kind: string;
  /** When the thing happened (epoch seconds). */
  at: number;
  camera?: string;
  eventId?: string;
  /** Whatever the source knows; kept as the ticket's sidecar. */
  payload: Record<string, unknown>;
}

/** Where a consumer takes tickets in. `create` is false when the ticket already exists. */
export interface TicketSink { create(ticket: Ticket): Promise<boolean> }

export interface IngestContext {
  /** The source's name in the config (several sources may share one type). */
  name: string;
  spec: SourceSpec;
  store: MediaStore;
  sink: TicketSink;
  /** Epoch seconds. */
  now: number;
  log: (line: string) => void;
}

export interface IngestResult { tickets: number; later: number; failed: string[] }

/** Something that turns a source (a recorder, a Dropbox folder, uploads) into tickets and files in the store. */
export interface Ingester {
  type: string;
  ingest(context: IngestContext): Promise<IngestResult>;
}

const registry = new Map<string, Ingester>();
export function registerIngester(ingester: Ingester): void { registry.set(ingester.type, ingester); }
export function getIngester(type: string): Ingester {
  const found = registry.get(type);
  if (!found) throw new Error(`no ingester for source type "${type}" (have: ${[...registry.keys()].join(', ') || 'none'})`);
  return found;
}
export function ingesters(): string[] { return [...registry.keys()]; }
