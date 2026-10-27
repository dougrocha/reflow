import { expect, mock, test } from 'bun:test';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const calls: unknown[][] = [];
const cache = await import('next/cache');
mock.module('next/cache', () => ({ ...cache, revalidateTag: (...args: unknown[]) => calls.push(args) }));
const { getBuilds, setBuildsForTests } = await import('../src/lib/builds/system');

test('the real production callback marks the document stale using max', async () => {
  const saved = process.env.REFLOW_DATA_ROOT;
  const dir = await mkdtemp(join(tmpdir(), 'r8-sol-profile-'));
  try {
    process.env.REFLOW_DATA_ROOT = dir;
    await mkdir(join(dir, '.builds'));
    await writeFile(join(dir, '.builds/publications.json'), JSON.stringify({ fw9: { generation: 1, publishedAt: 1, publishing: null } }));
    setBuildsForTests(undefined);
    expect(await getBuilds().invalidatePublished()).toEqual({ fw9: 1 });
    expect(calls).toEqual([['doc:fw9', 'max']]);
  } finally {
    setBuildsForTests(undefined);
    if (saved === undefined) delete process.env.REFLOW_DATA_ROOT;
    else process.env.REFLOW_DATA_ROOT = saved;
    await rm(dir, { recursive: true, force: true });
  }
});
