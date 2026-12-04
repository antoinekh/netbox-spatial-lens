// Where the reader left a drawing: the camera in 3D and the zoom of the 2D plan, read from and written to the URL hash.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

import { cameraFromUrl } from '../../static/netbox_spatial_lens/stage3d.js';

const ZOOM = readFileSync(new URL('../../static/netbox_spatial_lens/zoom.js', import.meta.url), 'utf8');
const PRESETS = { front: [0, 0, 1], angle: [1, 1, 1] };

test('a camera link names one of the stage presets', () => {
  assert.deepEqual(cameraFromUrl('front', PRESETS), { view: 'front' });
});

test('a camera link stands the camera where six numbers say', () => {
  assert.deepEqual(cameraFromUrl('1,2,3,4,5,-6', PRESETS), { at: [1, 2, 3, 4, 5, -6] });
});

test('a camera link that is neither is ignored', () => {
  for (const kept of [undefined, '', 'constructor', 'toString', 'rear', '1,2,3,4,5', '1,2,3,4,5,x']) {
    assert.equal(cameraFromUrl(kept, PRESETS), null, kept);
  }
});

/* A plan 2000 by 1000 centimetres, with its zoom buttons, on a page whose hash is `hash`. */
function plan(hash) {
  const state = new URLSearchParams(hash);
  const attributes = { viewBox: '0 0 2000 1000' };
  let buttons = null;
  const svg = {
    viewBox: { baseVal: { x: 0, y: 0, width: 2000, height: 1000 } },
    getAttribute: (name) => attributes[name],
    setAttribute: (name, value) => (attributes[name] = value),
    classList: { toggle() {}, remove() {}, contains: () => false },
    addEventListener() {},
    closest: () => ({
      querySelector: () => ({ addEventListener: (_type, handler) => (buttons = handler) }),
    }),
  };
  const lensState = {
    get: (key) => state.getAll(key),
    set: (key, values) => {
      state.delete(key);
      values.forEach((value) => state.append(key, value));
    },
  };
  const document = { querySelectorAll: (selector) => (selector === 'svg[data-lens-zoomable]' ? [svg] : []) };
  vm.runInNewContext(ZOOM, { window: { lensState }, document });
  const press = (zoom) => buttons({ target: { closest: () => ({ dataset: { lensZoom: zoom } }) } });
  return { viewBox: () => attributes.viewBox, kept: () => state.get('zoom'), press };
}

test('the plan opens on the zoom its link asks for', () => {
  assert.equal(plan('zoom=500,200,400').viewBox(), '500 200 400 200');
});

test('a zoom from a link is kept inside the plan and within the deepest zoom', () => {
  assert.equal(plan('zoom=1900,900,400').viewBox(), '1600 800 400 200');
  assert.equal(plan('zoom=0,0,10').viewBox(), `0 0 ${2000 / 12} ${1000 / 12}`);
});

test('a zoom from a link that is not three numbers is ignored', () => {
  for (const hash of ['zoom=abc', 'zoom=1,2', 'zoom=1,2,0', '']) {
    assert.equal(plan(hash).viewBox(), '0 0 2000 1000', hash);
  }
});

test('zooming in writes the zoom, and fitting the plan again clears it', () => {
  const page = plan('');
  page.press('in');
  assert.match(page.kept(), /^\d+,\d+,\d+$/);
  page.press('fit');
  assert.equal(page.kept(), null);
});
