// state.js runs here against a stand-in page, because the rule it applies to a link lives only in the browser.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('../../static/netbox_spatial_lens/state.js', import.meta.url), 'utf8');

function link(dropBands) {
  return { dataset: dropBands ? { lensKeepState: '', lensDropBands: dropBands } : { lensKeepState: '' }, hash: '' };
}

function open(hash, links = []) {
  const location = { pathname: '/floor/1/', search: '?colour=power', hash };
  const writes = [];
  const listeners = {};
  let pending = null;
  const window = {
    location,
    history: {
      state: null,
      replaceState(state, title, url) {
        writes.push(url);
        location.hash = url.includes('#') ? url.slice(url.indexOf('#')) : '';
      },
    },
    addEventListener: (type, handler) => (listeners[type] = handler),
  };
  const document = {
    querySelectorAll: (selector) => (selector === 'a[data-lens-keep-state]' ? links : []),
  };
  const timers = {
    setTimeout: (handler) => (pending = handler),
    clearTimeout: () => (pending = null),
  };
  vm.runInNewContext(SCRIPT, { window, document, URLSearchParams, ...timers });
  return {
    lensState: window.lensState,
    writes,
    leave: () => listeners.pagehide(),
    tick: () => pending && pending(),
  };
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
  page.lensState.set('mode', ['colour']);
  assert.equal(colouring.hash, 'mode=colour');
  page.lensState.set('mode', []);
  assert.equal(colouring.hash, '');
});

test('a change reaches the address at once, so a reload right after it keeps it', () => {
  const page = open('#view=2d');
  page.lensState.set('find', ['srv']);
  assert.deepEqual(page.writes, ['/floor/1/?colour=power#view=2d&find=srv']);
});

test('a burst of changes reaches the address at once, then once more with the last value', () => {
  const page = open('');
  ['1,2,3,4,5,6', '7,8,9,10,11,12', 'front'].forEach((camera) => page.lensState.set('camera', [camera]));
  assert.deepEqual(page.lensState.get('camera'), ['front']);
  assert.deepEqual(page.writes, ['/floor/1/?colour=power#camera=1%2C2%2C3%2C4%2C5%2C6']);
  page.tick();
  assert.deepEqual(page.writes.at(-1), '/floor/1/?colour=power#camera=front');
  assert.equal(page.writes.length, 2);
});

test('the last change of a burst reaches the address as the page is left, for the way back', () => {
  const page = open('');
  ['1,2,3,4,5,6', 'front'].forEach((camera) => page.lensState.set('camera', [camera]));
  page.leave();
  assert.equal(page.writes.at(-1), '/floor/1/?colour=power#camera=front');
});

test('a value set again unchanged writes nothing', () => {
  const colouring = link('devices');
  const page = open('', [colouring]);
  page.lensState.set('camera', ['front']);
  colouring.hash = 'untouched';
  page.lensState.set('camera', ['front']);
  page.tick();
  assert.equal(page.writes.length, 1);
  assert.equal(colouring.hash, 'untouched');
});
