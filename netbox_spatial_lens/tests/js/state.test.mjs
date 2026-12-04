// state.js runs here against a stand-in page, because the rule it applies to a link lives only in the browser.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('../../static/netbox_spatial_lens/state.js', import.meta.url), 'utf8');

function link(dropBands) {
  return { dataset: dropBands ? { lensKeepState: '', lensDropBands: dropBands } : { lensKeepState: '' }, hash: '' };
}

function open(hash, links) {
  const location = { pathname: '/floor/1/', search: '?colour=power', hash };
  const window = {
    location,
    history: {
      state: null,
      replaceState(state, title, url) {
        location.hash = url.includes('#') ? url.slice(url.indexOf('#')) : '';
      },
    },
    addEventListener() {},
  };
  const document = {
    querySelectorAll: (selector) => (selector === 'a[data-lens-keep-state]' ? links : []),
    addEventListener() {},
  };
  vm.runInNewContext(SCRIPT, { window, document, URLSearchParams });
  return window;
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

test('a write reaches the links before any click, so a new tab carries it', () => {
  const colouring = link('devices');
  const window = open('', [colouring]);
  window.lensState.set('mode', ['colour']);
  assert.equal(colouring.hash, 'mode=colour');
  window.lensState.set('mode', []);
  assert.equal(colouring.hash, '');
});
