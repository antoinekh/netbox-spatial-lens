// A script that does not parse breaks its whole drawing, and nothing else in the suite loads the scripts.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const STATIC = fileURLToPath(new URL('../../static/netbox_spatial_lens/', import.meta.url));
const MODULE_SYNTAX = /^(import|export)\b/m;

for (const name of readdirSync(STATIC).filter((file) => file.endsWith('.js'))) {
  test(`${name} parses`, () => {
    const source = readFileSync(`${STATIC}${name}`, 'utf8');
    // Read from stdin with its type named: `node --check` on a .js file that turns out to be a
    // module passes it without reporting its errors (Node 24.15).
    const type = MODULE_SYNTAX.test(source) ? 'module' : 'commonjs';
    const check = spawnSync(process.execPath, [`--input-type=${type}`, '--check'], { input: source, encoding: 'utf8' });
    assert.equal(check.status, 0, check.stderr);
  });
}
