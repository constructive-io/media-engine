import { getConnections, PgTestClient } from 'pgsql-test';

let pg: PgTestClient;
let teardown: () => Promise<void>;

beforeAll(async () => {
  ({ pg, teardown } = await getConnections());
});

afterAll(async () => {
  await teardown();
});

beforeEach(async () => {
  await pg.beforeEach();
});

afterEach(async () => {
  await pg.afterEach();
});

const photo = async (): Promise<string> => {
  const { rows } = await pg.query(
    `INSERT INTO media.assets (medium, path, content_hash)
     VALUES ('image', 'photos/example.jpg', 'hash-1') RETURNING id`
  );
  await pg.query(`INSERT INTO media_image.photos (asset_id, width, height) VALUES ($1, 400, 300)`, [rows[0].id]);
  return rows[0].id;
};

const person = async (slug: string): Promise<string> => {
  const { rows } = await pg.query(
    `INSERT INTO media.personas (slug, name) VALUES ($1, $1) RETURNING id`, [slug]
  );
  return rows[0].id;
};

describe('media_image.photos', () => {
  it('takes a date with how finely it is known and what says so', async () => {
    const id = await photo();
    const { rows } = await pg.query(
      `UPDATE media_image.photos SET taken_at = '1987-12-25', taken_precision = 'day', taken_source = 'person'
        WHERE asset_id = $1 RETURNING taken_source`, [id]
    );
    expect(rows).toEqual([{ taken_source: 'person' }]);
  });

  it('refuses a date that does not say how it is known', async () => {
    const id = await photo();
    await expect(
      pg.query(`UPDATE media_image.photos SET taken_at = '1987-12-25' WHERE asset_id = $1`, [id])
    ).rejects.toThrow();
  });

  it('goes away with the file it describes', async () => {
    const id = await photo();
    await pg.query(
      `INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, embedding)
       VALUES ($1, 0, 'test', 0.1, 0.1, 0.2, 0.2, '{0.6,0.8}')`, [id]
    );
    await pg.query(`DELETE FROM media.assets WHERE id = $1`, [id]);
    const { rows } = await pg.query(`SELECT count(*)::int AS n FROM media_image.faces`);
    expect(rows[0].n).toBe(0);
  });
});

describe('media_image.faces', () => {
  it('keeps a face when the person it was named for is removed', async () => {
    const id = await photo();
    const who = await person('ada');
    await pg.query(
      `INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, persona_id)
       VALUES ($1, 0, 'person', 0.1, 0.1, 0.2, 0.2, $2)`, [id, who]
    );
    await pg.query(`DELETE FROM media.personas WHERE id = $1`, [who]);
    const { rows } = await pg.query(`SELECT persona_id FROM media_image.faces`);
    expect(rows).toEqual([{ persona_id: null }]);
  });

  it('has numbers when a model found it, and none when a person drew it', async () => {
    const id = await photo();
    await expect(
      pg.query(
        `INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h)
         VALUES ($1, 0, 'test', 0.1, 0.1, 0.2, 0.2)`, [id]
      )
    ).rejects.toThrow();
  });

  it('is a box inside the photograph', async () => {
    const id = await photo();
    await expect(
      pg.query(
        `INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h)
         VALUES ($1, 0, 'person', 1.2, 0.1, 0.2, 0.2)`, [id]
      )
    ).rejects.toThrow();
  });
});

describe('media_image.moves', () => {
  it('only records a move to somewhere else', async () => {
    await expect(
      pg.query(
        `INSERT INTO media_image.moves (batch, mode, from_path, to_path)
         VALUES (gen_random_uuid(), 'rename', 'a.jpg', 'a.jpg')`
      )
    ).rejects.toThrow();
  });
});

describe('sorting', () => {
  const hash = 'a'.repeat(64);

  it('keeps one lasting id per photograph', async () => {
    const id = await photo();
    await pg.query(`UPDATE media_image.photos SET sha256 = $2, photo_id = 'aaaaaaaaaa' WHERE asset_id = $1`, [id, hash]);
    const { rows } = await pg.query(
      `INSERT INTO media.assets (medium, path, content_hash) VALUES ('image', 'photos/other.jpg', 'hash-2') RETURNING id`
    );
    await pg.query(`INSERT INTO media_image.photos (asset_id) VALUES ($1)`, [rows[0].id]);
    await expect(
      pg.query(`UPDATE media_image.photos SET photo_id = 'aaaaaaaaaa' WHERE asset_id = $1`, [rows[0].id])
    ).rejects.toThrow();
  });

  it('forgets the files a photograph was found as when it goes', async () => {
    const id = await photo();
    await pg.query(`INSERT INTO media_image.copies (path, asset_id, sha256) VALUES ('a/x.jpg', $1, $2), ('b/x.jpg', $1, $2)`, [id, hash]);
    await pg.query(`DELETE FROM media.assets WHERE id = $1`, [id]);
    const { rows } = await pg.query(`SELECT count(*)::int AS n FROM media_image.copies`);
    expect(rows[0].n).toBe(0);
  });

  it('takes a short name fit for a file name, and nothing else', async () => {
    const id = await person('ada-example');
    await pg.query(`INSERT INTO media_image.people (persona_id, short_name) VALUES ($1, 'Ada-E')`, [id]);
    await expect(
      pg.query(`UPDATE media_image.people SET short_name = 'Ada E/1' WHERE persona_id = $1`, [id])
    ).rejects.toThrow();
  });

  it('records a sort and a file set aside as moves', async () => {
    const { rows } = await pg.query(
      `INSERT INTO media_image.moves (batch, mode, from_path, to_path)
       VALUES (gen_random_uuid(), 'sort', 'a.jpg', 'Sorted/a.jpg'), (gen_random_uuid(), 'aside', 'b.jpg', 'Duplicates/b.jpg')
       RETURNING mode`
    );
    expect(rows.map((row: { mode: string }) => row.mode)).toEqual(['sort', 'aside']);
  });
});

describe('look-alikes', () => {
  const two = async (): Promise<[string, string]> => {
    const { rows } = await pg.query(
      `INSERT INTO media.assets (medium, path, content_hash)
       VALUES ('image', 'a.jpg', 'ha'), ('image', 'b.jpg', 'hb') RETURNING id`
    );
    const ids = rows.map((row: { id: string }) => row.id).sort();
    return [ids[0], ids[1]];
  };

  it('keeps each pair once, in order, with what a person said of it', async () => {
    const [a, b] = await two();
    await pg.query(
      `INSERT INTO media_image.alike (a, b, distance, edges, sure, verdict) VALUES ($1, $2, 3, 0.9, true, 'different')`, [a, b]
    );
    await expect(
      pg.query(`INSERT INTO media_image.alike (a, b, distance, edges, sure) VALUES ($2, $1, 3, 0.9, true)`, [a, b])
    ).rejects.toThrow();
  });

  it('forgets a file set aside when the copy kept goes', async () => {
    const [a] = await two();
    await pg.query(
      `INSERT INTO media_image.merged (sha256, quick_hash, keeper) VALUES ($1, 'q', $2)`, ['b'.repeat(64), a]
    );
    await pg.query(`DELETE FROM media.assets WHERE id = $1`, [a]);
    const { rows } = await pg.query(`SELECT count(*)::int AS n FROM media_image.merged`);
    expect(rows[0].n).toBe(0);
  });
});

describe('readings', () => {
  const read = (page: string, model: string, recipe = '') =>
    pg.query(
      `INSERT INTO media_image.readings (page, reader, model, recipe, text, lines)
       VALUES ($1, 'onnx', $2, $3, 'A LINE', '[{"text": "A LINE", "box": [0.1, 0.1, 0.5, 0.02], "confidence": 0.9}]')`,
      [page, model, recipe]
    );

  it('keeps one reading of a page for each reader, model and recipe', async () => {
    await read('a'.repeat(64) + ':p1@200', 'small');
    await read('a'.repeat(64) + ':p1@200', 'small', 'another prompt');
    await read('a'.repeat(64) + ':p1@200', 'larger');
    await expect(read('a'.repeat(64) + ':p1@200', 'small')).rejects.toThrow();
  });

  it('refuses lines that are not a list', async () => {
    await expect(
      pg.query(`INSERT INTO media_image.readings (page, reader, model, text, lines) VALUES ('p', 'onnx', 'm', '', '{}')`)
    ).rejects.toThrow();
  });
});

describe('reading choices', () => {
  it('keeps one choice for each disagreement on a page, with who made it', async () => {
    const choose = (chosen: string) =>
      pg.query(
        `INSERT INTO media_image.reading_choices (page, main, second, before, after, chosen, chosen_by)
         VALUES ('p', 'lease', 'least', 'at', 'thirty', $1, 'a reviewer')`, [chosen]
      );
    await choose('lease');
    await expect(choose('least')).rejects.toThrow();
  });

  it('refuses a choice nobody made', async () => {
    await expect(
      pg.query(`INSERT INTO media_image.reading_choices (page, main, second, chosen, chosen_by)
                VALUES ('p', 'a', 'b', 'a', '')`)
    ).rejects.toThrow();
  });
});
