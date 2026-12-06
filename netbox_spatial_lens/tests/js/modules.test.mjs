// Only a page's entry does something when it is imported, and it only starts what other modules hold, so every
// feature can be imported, as these tests do, without a page.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const graph = JSON.parse(readFileSync(new URL('../../modules.json', import.meta.url), 'utf8'));
const imported = new Set(Object.values(graph).flat());
// A module no other module imports is a page's entry.
const entries = Object.keys(graph).filter((name) => !imported.has(name));
const COMMENTS = /\/\*[\s\S]*?\*\/|\/\/.*$/gm;

test('the entries are the scripts the pages load', () => {
  assert.deepEqual(entries.sort(), ['editor', 'floor', 'layer_upload', 'rack', 'world']);
});

for (const entry of entries) {
  test(`the ${entry} entry declares no function of its own`, () => {
    const source = readFileSync(new URL(`../../static/netbox_spatial_lens/${entry}.js`, import.meta.url), 'utf8');
    assert.doesNotMatch(source.replace(COMMENTS, ''), /\bfunction\b|=>/);
  });
}

for (const name of Object.keys(graph).filter((module) => imported.has(module))) {
  test(`${name} imports without a page`, async () => {
    await import(`lens/${name}`);
  });
}
