// state.js runs here against a stand-in page, because the rule it applies to a link lives only in the browser.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const SCRIPT = readFileSync(new URL('../../static/netbox_spatial_lens/state.js', import.meta.url), 'utf8');

function link(keep) {
  return { dataset: { lensKeepState: keep }, hash: '' };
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

test('a colouring link carries every key but the picked bands', () => {
  const colouring = link('narrowing');
  open('#mode=colour&band-racks=a&band-racks=b&pick-tenant=1&pick-tenant=2', [colouring]);
  assert.equal(colouring.hash, 'mode=colour&pick-tenant=1&pick-tenant=2');
});

test('the cable runs link carries the picked bands too', () => {
  const runs = link('all');
  open('#band-racks=a&band-racks=b&view=2d', [runs]);
  assert.equal(runs.hash, 'band-racks=a&band-racks=b&view=2d');
});

test('a write reaches the links before any click, so a new tab carries it', () => {
  const colouring = link('narrowing');
  const window = open('', [colouring]);
  window.lensState.set('mode', ['colour']);
  assert.equal(colouring.hash, 'mode=colour');
  window.lensState.set('mode', []);
  assert.equal(colouring.hash, '');
});
