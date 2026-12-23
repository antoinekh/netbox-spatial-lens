// Only a page's entry does something when it is imported, so every other module imports, as these tests do, without a page.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const graph = JSON.parse(readFileSync(new URL('../../modules.json', import.meta.url), 'utf8'));
const imported = new Set(Object.values(graph).flat());
// A module no other module imports is a page's entry.
const entries = Object.keys(graph).filter((name) => !imported.has(name));

test('the entries are the scripts the pages load', () => {
  assert.deepEqual(entries.sort(), ['editor', 'floor', 'ip', 'layer_upload', 'rack', 'world']);
});

for (const name of Object.keys(graph).filter((module) => imported.has(module))) {
  test(`${name} imports without a page`, async () => {
    await import(`lens/${name}`);
  });
}
