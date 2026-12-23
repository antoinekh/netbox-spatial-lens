// The view state against a stand-in page, because the rule it applies to a link lives only in the browser.
import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';

import { startViewState } from '../../static/netbox_spatial_lens/state.js';

beforeEach(() => mock.timers.enable({ apis: ['setTimeout', 'Date'], now: 1_000_000 }));
afterEach(() => {
  mock.timers.reset();
  delete globalThis.window;
  delete globalThis.document;
});

/* A link with only what an HTML and an SVG one share: `hash` is this test's own reading of its address. */
function link(dropBands) {
  return {
    dataset: dropBands ? { lensKeepState: '', lensDropBands: dropBands } : { lensKeepState: '' },
    href: '/floor/1/?colour=space',
    getAttribute() {
      return this.href;
    },
    setAttribute(_name, value) {
      this.href = value;
    },
    get hash() {
      return this.href.split('#')[1] ?? '';
    },
  };
}

/* A page at `hash` holding `links`, its view state started, and what it wrote to the address. */
function open(hash, links = []) {
  const location = { pathname: '/floor/1/', search: '?colour=power', hash };
  const writes = [];
  const listeners = {};
  globalThis.window = {
    location,
    history: {
      state: null,
      replaceState(_state, _title, url) {
        writes.push(url);
        location.hash = url.includes('#') ? url.slice(url.indexOf('#')) : '';
      },
    },
    addEventListener: (type, handler) => {
      listeners[type] = handler;
    },
  };
  globalThis.document = {
    querySelectorAll: (selector) => (selector === 'a[data-lens-keep-state]' ? links : []),
  };
  return { state: startViewState(), writes, leave: () => listeners.pagehide() };
}

test('a colouring link drops the bands of the legend it recolours and carries the rest', () => {
  const colouring = link('devices');
  open('#mode=colour&band-devices=a&band-devices=b&band-cables=interface&pick-cables=1&pick-cables=2', [colouring]);
  assert.equal(colouring.hash, 'mode=colour&band-cables=interface&pick-cables=1&pick-cables=2');
});

test('the cable runs link carries every band', () => {
  const runs = link();
  open('#band-racks=a&band-racks=b&view=2d', [runs]);
  assert.equal(runs.hash, 'band-racks=a&band-racks=b&view=2d');
});

test('a write reaches the links at once, so a new tab carries it', () => {
  const colouring = link('devices');
  const page = open('', [colouring]);
  page.state.set('mode', ['colour']);
  assert.equal(colouring.hash, 'mode=colour');
  page.state.set('mode', []);
  assert.equal(colouring.href, '/floor/1/?colour=space');
});

test('a change reaches the address at once, so a reload right after it keeps it', () => {
  const page = open('#view=2d');
  page.state.set('find', ['srv']);
  assert.deepEqual(page.writes, ['/floor/1/?colour=power#view=2d&find=srv']);
});

test('a burst of changes reaches the address at once, then once more with the last value', () => {
  const page = open('');
  for (const camera of ['1,2,3,4,5,6', '7,8,9,10,11,12', 'front']) page.state.set('camera', [camera]);
  assert.deepEqual(page.state.get('camera'), ['front']);
  assert.deepEqual(page.writes, ['/floor/1/?colour=power#camera=1%2C2%2C3%2C4%2C5%2C6']);
  mock.timers.tick(500);
  assert.equal(page.writes.at(-1), '/floor/1/?colour=power#camera=front');
  assert.equal(page.writes.length, 2);
});

test('the last change of a burst reaches the address as the page is left, for the way back', () => {
  const page = open('');
  for (const camera of ['1,2,3,4,5,6', 'front']) page.state.set('camera', [camera]);
  page.leave();
  assert.equal(page.writes.at(-1), '/floor/1/?colour=power#camera=front');
});

test('a value set again unchanged writes nothing', () => {
  const colouring = link('devices');
  const page = open('', [colouring]);
  page.state.set('camera', ['front']);
  colouring.href = '#untouched';
  page.state.set('camera', ['front']);
  mock.timers.tick(500);
  assert.equal(page.writes.length, 1);
  assert.equal(colouring.hash, 'untouched');
});

test('a link a value leaves out does not carry it, also when the page opens with that value', () => {
  const found = link();
  const other = link();
  const page = open('#view=2d&find=branches', [found, other]);
  page.state.set('find', ['branches'], [found]);
  assert.equal(found.hash, 'view=2d');
  assert.equal(other.hash, 'view=2d&find=branches');
  page.state.set('find', ['10.0.'], []);
  assert.equal(found.hash, 'view=2d&find=10.0.');
});
