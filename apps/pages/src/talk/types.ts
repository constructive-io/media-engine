// What goes over the conversation's socket, and what the page keeps of it.

/** What the engine says it is doing. */
export type Doing = 'listening' | 'thinking' | 'speaking';

/** How long a turn waited for each thing, in milliseconds. */
export type Timing = { heard_ms?: number; first_word_ms?: number; first_sentence_ms?: number; first_sound_ms?: number };

/** What is on the other end, told once when a conversation opens. */
export type About = { hears: boolean; text?: string; speech?: string; transcription?: string; ears?: string };

/** Everything the engine tells that is not sound. */
export type Told =
  | ({ type: 'ready' } & About)
  | { type: 'state'; value: Doing }
  | { type: 'hearing' }
  | { type: 'heard'; text: string }
  | { type: 'said'; text: string }
  | { type: 'hush' }
  | ({ type: 'timing' } & Timing)
  | { type: 'trouble'; text: string }
  | { type: 'done' };

/** A sentence of an answer: written, being said, said, or never said because the answer was stopped. */
export type Sentence = { id: number; text: string; at: 'written' | 'sounding' | 'said' | 'dropped' };

/** One thing in the conversation as the page shows it. */
export type Entry =
  | { kind: 'you'; id: number; text: string }
  | { kind: 'it'; id: number; sentences: Sentence[]; timing?: Timing; stopped?: boolean }
  | { kind: 'trouble'; id: number; text: string }
  | { kind: 'note'; id: number; text: string };

/** The socket: not yet open, open, or gone and being tried again. */
export type Reach = 'connecting' | 'open' | 'lost';

/** What the page shows it is doing: the engine's three, and what only the page knows. */
export type Showing = 'connecting' | 'lost' | 'off' | 'typed' | 'listening' | 'hearing' | 'thinking' | 'speaking';

/** How the microphone is opened. */
export type MicSettings = { device: string; echo: boolean; noise: boolean; level: boolean };

/** The conversation in words, to paste somewhere. */
export function written(entries: Entry[]): string {
  return entries
    .map((entry) => {
      if (entry.kind === 'you') return `You: ${entry.text}`;
      if (entry.kind === 'it') {
        const said = entry.sentences.filter((sentence) => sentence.at !== 'dropped').map((sentence) => sentence.text);
        return said.length ? `It: ${said.join(' ')}` : '';
      }
      return '';
    })
    .filter(Boolean)
    .join('\n\n');
}

/** A turn's times in words, the one waited for first. */
export function timed(timing: Timing): string[] {
  const parts: string[] = [];
  if (timing.first_sound_ms != null) parts.push(`first sound ${timing.first_sound_ms.toLocaleString()} ms`);
  if (timing.heard_ms != null) parts.push(`written down in ${timing.heard_ms.toLocaleString()} ms`);
  if (timing.first_word_ms != null) parts.push(`first word ${timing.first_word_ms.toLocaleString()} ms`);
  return parts;
}
