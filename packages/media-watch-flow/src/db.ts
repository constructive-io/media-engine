import { Pool } from 'pg';

let pools = new Map<string, Pool>();

export function pool(url: string): Pool {
  let found = pools.get(url);
  if (!found) {
    found = new Pool({ connectionString: url, max: 3 });
    pools.set(url, found);
  }
  return found;
}

export async function closeAll(): Promise<void> {
  await Promise.all([...pools.values()].map(p => p.end()));
  pools = new Map();
}
