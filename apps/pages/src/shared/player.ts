// A player of pieces: stretches of recordings played one after another, straight from the files, with
// nothing made first. The pages that play a cut (the cut editor now; the review page and the viewer next)
// give it their pieces and draw around it.

/** A stretch of a recording: which file (by the number the engine serves it under) and from when to when,
 * in the file's own seconds. A piece with no file is held for its length, and `why` says why. */
export type Clip = { id: number; file: number | null; from: number; to: number; why?: string | null };

/** Where the player is: the piece, seconds into it, and whether it has reached its end. */
export type At = { clip: Clip; index: number; into: number; over: boolean };

export class SequencePlayer {
  clips: Clip[] = [];
  /** The piece that is playing or stood on, by its place; -1 for none. */
  cur = -1;
  playing = false;
  /** The recordings the browser could not play, and what to say of each. */
  bad: Record<number, string> = {};
  /** Called every frame with where the player is (null when it is on no piece). */
  onTick: ((at: At | null) => void) | null = null;
  /** Called when playing moves on to another piece. */
  onEnter: ((clip: Clip) => void) | null = null;

  private videos = new Map<number, HTMLVideoElement>();
  private held = { from: 0, into: 0 };
  private stopAtEnd = false;
  private seeking = 0;
  private stage: HTMLElement | null = null;
  private frame = 0;
  private listeners = new Set<() => void>();
  private version = 0;
  private filter = '';

  constructor(private readonly source: (file: number) => string) {}

  // For React: `useSyncExternalStore(player.subscribe, player.snapshot)`.
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  snapshot = (): number => this.version;
  private changed(): void {
    this.version += 1;
    for (const listener of this.listeners) listener();
  }

  /** Put the player's pictures in an element, and start reading where it is. */
  mount(stage: HTMLElement): () => void {
    this.stage = stage;
    for (const video of this.videos.values()) stage.prepend(video);
    const tick = () => {
      this.frame = requestAnimationFrame(tick);
      const at = this.now();
      if (at && this.playing && at.over) {
        if (this.stopAtEnd) this.pause();
        else if (this.cur + 1 < this.clips.length) void this.playAt(this.cur + 1);
        else {
          this.pause();
          this.cur = -1;
          this.changed();
        }
      }
      this.onTick?.(this.now());
    };
    this.frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(this.frame);
      this.pause();
      this.stage = null;
    };
  }

  video(file: number): HTMLVideoElement {
    let video = this.videos.get(file);
    if (!video) {
      video = document.createElement('video');
      video.preload = 'metadata';
      video.playsInline = true;
      video.src = this.source(file);
      video.className = 'absolute inset-0 hidden h-full w-full bg-black object-contain';
      video.style.filter = this.filter;
      video.addEventListener('error', () => {
        this.bad[file] = 'this browser cannot play this recording as it is';
        this.changed();
      });
      video.addEventListener('loadedmetadata', () => this.changed());
      this.videos.set(file, video);
      this.stage?.prepend(video);
    }
    return video;
  }

  /** How the pictures are tinted, as CSS reads it (`contrast(1.1) saturate(1.2)`); empty for as they are. */
  tint(filter: string): void {
    this.filter = filter;
    for (const video of this.videos.values()) video.style.filter = filter;
  }

  /** How long a recording is, once the browser has read it. */
  duration(file: number | null): number | null {
    const video = file == null ? null : this.videos.get(file);
    return video && Number.isFinite(video.duration) ? video.duration : null;
  }

  playable(clip: Clip | null | undefined): clip is Clip & { file: number } {
    return !!clip && clip.file != null && !this.bad[clip.file];
  }

  /** The pieces to play. The piece the player was on is kept when it is still among them. */
  setClips(clips: Clip[]): void {
    const on = this.clips[this.cur]?.id;
    this.clips = clips;
    for (const clip of clips) if (clip.file != null) this.video(clip.file);
    this.cur = on == null ? -1 : clips.findIndex((clip) => clip.id === on);
    this.changed();
  }

  private show(clip: Clip | null): void {
    for (const [file, video] of this.videos) {
      const on = this.playable(clip) && clip.file === file;
      video.classList.toggle('hidden', !on);
      if (!on) video.pause();
    }
  }

  private seek(video: HTMLVideoElement, t: number): Promise<boolean> {
    const mine = ++this.seeking;
    return new Promise((done) => {
      const go = () => {
        if (Math.abs(video.currentTime - t) < 0.01) return done(mine === this.seeking);
        video.addEventListener('seeked', () => done(mine === this.seeking), { once: true });
        video.currentTime = t;
      };
      if (video.readyState >= 1) go();
      else video.addEventListener('loadedmetadata', go, { once: true });
    });
  }

  /** Go to a piece, `into` seconds into it; it plays on from there when the player is playing. */
  async playAt(index: number, into = 0): Promise<void> {
    if (index < 0 || index >= this.clips.length) {
      this.pause();
      this.cur = -1;
      this.changed();
      return;
    }
    const entered = this.cur !== index;
    this.cur = index;
    const clip = this.clips[index];
    this.show(clip);
    this.held = { from: performance.now() - into * 1000, into };
    this.changed();
    if (entered) this.onEnter?.(clip);
    if (!this.playable(clip)) return;
    const video = this.video(clip.file);
    if ((await this.seek(video, Math.max(0, clip.from + into))) && this.playing && this.cur === index)
      video.play().catch(() => this.pause());
  }

  /** Play: from the piece given, or on from where the player is, or from the start. `once` stops at the
   * end of the piece. */
  play(from?: { id: number; into?: number; once?: boolean }): void {
    if (!this.clips.length) return;
    this.playing = true;
    this.stopAtEnd = !!from?.once;
    this.changed();
    if (from) {
      const index = this.clips.findIndex((clip) => clip.id === from.id);
      if (index >= 0) return void this.playAt(index, from.into ?? 0);
    }
    if (this.cur < 0) return void this.playAt(0);
    const clip = this.clips[this.cur];
    if (this.playable(clip)) this.video(clip.file).play().catch(() => this.pause());
    else this.held.from = performance.now() - this.held.into * 1000;
  }

  pause(): void {
    const was = this.playing;
    this.playing = false;
    this.stopAtEnd = false;
    for (const video of this.videos.values()) video.pause();
    if (was) this.changed();
  }

  /** Stand on a piece without playing: its picture `into` seconds in. */
  stand(id: number, into = 0): void {
    this.pause();
    const index = this.clips.findIndex((clip) => clip.id === id);
    if (index < 0) {
      this.cur = -1;
      this.show(null);
      this.changed();
      return;
    }
    void this.playAt(index, into);
  }

  /** Show a moment of a piece's recording while something is dragged: the frame at `t`, in the file's own
   * seconds, which may be outside the piece. */
  scrub(id: number, t: number): void {
    const index = this.clips.findIndex((clip) => clip.id === id);
    const clip = this.clips[index];
    if (!this.playable(clip)) return;
    if (this.playing) this.pause();
    if (this.cur !== index) {
      this.cur = index;
      this.show(clip);
      this.changed();
    }
    const video = this.video(clip.file);
    this.seeking += 1;
    if (video.readyState >= 1) video.currentTime = Math.max(0, t);
  }

  now(): At | null {
    const clip = this.clips[this.cur];
    if (!clip) return null;
    const length = clip.to - clip.from;
    if (!this.playable(clip)) {
      if (this.playing) this.held.into = (performance.now() - this.held.from) / 1000;
      return { clip, index: this.cur, into: Math.min(this.held.into, length), over: this.held.into >= length };
    }
    const video = this.video(clip.file);
    const t = video.currentTime;
    return { clip, index: this.cur, into: t - clip.from, over: !video.seeking && (t >= clip.to - 0.02 || video.ended) };
  }
}
