import type { PlaceConfig, RuleConfig } from './config';
import { pool } from './db';
import { media } from './exec';
import type { Item } from './inbox';
import { decide, Decision, Facts, factsOf, RuleHelpers } from './rules';
import { openStore } from './store';

/** Put items' stills on record and look at them with the engine's models: one `media watch probe` for all. */
export async function probe(place: PlaceConfig, items: Item[], executor?: string): Promise<Map<string, any>> {
  const store = openStore(place);
  const stills = [];
  for (const item of items) for (const s of item.stills) stills.push({ key: item.key, path: await store.localPath(s.key), camera: item.camera, at: s.at });
  const byKey = new Map<string, any>();
  if (!stills.length) return byKey;
  const ran = await media(place, ['watch', 'probe', '--stills', '-'], { input: JSON.stringify(stills), executor });
  const out = JSON.parse(ran.stdout.trim().split('\n').pop() || '{}');
  for (const item of items) byKey.set(item.key, { stills: (out.stills ?? []).filter((s: any) => s.key === item.key), notes: out.notes, failed: out.failed, seconds: ran.seconds });
  return byKey;
}

/** Earlier items that look like this one: alike clothes, with each camera's own look taken out. */
export function helpers(place: PlaceConfig, key: string): RuleHelpers {
  return {
    async returns(rule: RuleConfig, f: Facts): Promise<number> {
      if (!f.bestSighting) return 0;
      const { rows } = await pool(place.database).query(
        `WITH me AS (SELECT reid FROM media_watch.sightings WHERE id = $1 AND reid IS NOT NULL),
              m AS (SELECT avg(s.reid) AS mean FROM media_watch.sightings s
                      JOIN media_watch.frames fr ON fr.asset_id = s.asset_id
                      JOIN media_watch.cameras c ON c.id = fr.camera_id
                     WHERE c.slug = $2 AND s.kind = 'person' AND s.reid IS NOT NULL
                       AND fr.seen_at BETWEEN to_timestamp($3) - interval '1 day' AND to_timestamp($3))
         SELECT count(*)::int AS n FROM media_watch.inbox i, me, m
          WHERE i.key <> $4 AND i.camera = ANY($5) AND i.status <> 'new'
            AND i.seen_at BETWEEN to_timestamp($3) - make_interval(mins => $6) AND to_timestamp($3)
            AND EXISTS (SELECT 1 FROM media_watch.sightings s
                         WHERE s.asset_id = ANY(i.assets) AND s.kind = 'person' AND s.reid IS NOT NULL
                           AND 1 - ((s.reid - m.mean) <=> (me.reid - m.mean)) >= $7)`,
        [f.bestSighting, f.camera, f.at, key, rule.cameras ?? [f.camera], rule.within_minutes ?? 60, rule.like ?? 0.35]);
      return rows[0]?.n ?? 0;
    }
  };
}

export interface Triaged { item: Item; facts: Facts; decision: Decision }

/** The cheap look at every waiting item and the rules' decision for each, written to the database as it is made. */
export async function triage(place: PlaceConfig, items: Item[]): Promise<Triaged[]> {
  if (!items.length) return [];
  const probes = await probe(place, items);
  const db = pool(place.database);
  const done: Triaged[] = [];
  for (const item of items) {
    const found = probes.get(item.key);
    item.probe = found;
    const assets = (found?.stills ?? []).map((s: any) => s.asset);
    await db.query('UPDATE media_watch.inbox SET probe = $2, assets = $3 WHERE key = $1', [item.key, found, assets]);
    const duration = item.start != null && item.end != null ? item.end - item.start : undefined;
    const facts = factsOf(place, item.camera, item.at, found, duration);
    const decision = await decide(place, facts, helpers(place, item.key));
    await db.query('UPDATE media_watch.inbox SET status = $2, decision = $3, reason = $4, facts = $5, decided_at = now() WHERE key = $1',
      [item.key, decision.decision === 'discard' ? 'discarded' : 'queued', decision.decision, decision.reason, facts]);
    item.status = decision.decision === 'discard' ? 'discarded' : 'queued';
    item.decision = decision.decision;
    item.reason = decision.reason;
    done.push({ item, facts, decision });
  }
  return done;
}
