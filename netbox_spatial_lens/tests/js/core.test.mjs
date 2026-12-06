// The helpers every page shares, run in Node: they touch no more of the page than a stand-in can give them.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  EVENTS,
  errorText,
  escapeHtml,
  pngOf,
  readConfig,
  requiredData,
  requiredElement,
  requiredNumber,
} from '../../static/netbox_spatial_lens/core.js';

test('escaping makes text safe in an element and in a quoted attribute', () => {
  assert.equal(
    escapeHtml('<a href="x" title=\'y\'>R&D</a>'),
    '&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;R&amp;D&lt;/a&gt;'
  );
});

test('escaping turns nothing into an empty string and anything else into its text', () => {
  assert.equal(escapeHtml(null), '');
  assert.equal(escapeHtml(undefined), '');
  assert.equal(escapeHtml(42), '42');
});

test('a config is read from the script element that holds it, and is null when there is none', () => {
  globalThis.document = {
    getElementById: (id) => (id === 'lens-rack-config' ? { textContent: '{"traceUrl": "/trace/"}' } : null),
  };
  try {
    assert.deepEqual(readConfig('lens-rack-config'), { traceUrl: '/trace/' });
    assert.equal(readConfig('lens-missing-config'), null);
  } finally {
    delete globalThis.document;
  }
});

test('a failure reads as its message, and anything else thrown as its text', () => {
  assert.equal(errorText(new Error('POST /api/ returned 403')), 'POST /api/ returned 403');
  assert.equal(errorText(new TypeError('Failed to fetch')), 'Failed to fetch');
  assert.equal(errorText('timed out'), 'timed out');
  assert.equal(errorText(undefined), 'undefined');
});

test('a required element is found, and a missing one names what the page lacks', () => {
  const button = { id: 'save' };
  const root = { querySelector: (selector) => (selector === '[data-lens-save]' ? button : null) };
  assert.equal(requiredElement(root, '[data-lens-save]'), button);
  assert.throws(() => requiredElement(root, '[data-lens-undo]'), /\[data-lens-undo\]/);
});

test('a canvas gives its PNG, and one too large to encode fails rather than giving nothing', async () => {
  const png = new Blob(['png'], { type: 'image/png' });
  const canvas = (blob) => ({ toBlob: (done, type) => done(type === 'image/png' ? blob : null) });
  assert.equal(await pngOf(canvas(png)), png);
  await assert.rejects(pngOf(canvas(null)), /PNG/);
});

test('a data attribute the template always writes is read, and a missing one is named', () => {
  const rack = { dataset: { rackId: '7', x: '120.5', name: '' } };
  assert.equal(requiredData(rack, 'rackId'), '7');
  assert.equal(requiredData(rack, 'name'), '');
  assert.equal(requiredNumber(rack, 'x'), 120.5);
  assert.throws(() => requiredData(rack, 'depth'), /data-depth/);
  assert.throws(() => requiredNumber(rack, 'name'), /data-name/);
});

test('the event names are fixed', () => {
  assert.deepEqual({ ...EVENTS }, { FILTER: 'lens:filter', FINDER: 'lens:finder' });
  assert.ok(Object.isFrozen(EVENTS));
});
