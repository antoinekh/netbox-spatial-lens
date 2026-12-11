// Panning a zoomed plan in the layout editor: a press drags the view, unless the editor drags what it lands on.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { AREA } from 'lens/kinds';
import { makeZoomable } from 'lens/zoom';

/* A zoomed plan in the layout editor with the classes given: whether a press on an area, then a move, pans the view. */
function pansFromAnArea(classes) {
  const names = new Set(['is-zoomed', 'lens-floor--editing', ...classes]);
  const listeners = {};
  const svg = {
    viewBox: { baseVal: { x: 0, y: 0, width: 2000, height: 1000 } },
    getAttribute: () => '0 0 2000 1000',
    setAttribute() {},
    classList: { toggle() {}, remove() {}, add: (name) => names.add(name), contains: (name) => names.has(name) },
    addEventListener: (type, handler) => (listeners[type] = handler),
    closest: () => null,
    getScreenCTM: () => ({ inverse: () => null }),
    createSVGPoint: () => ({ matrixTransform: () => ({ x: 0, y: 0 }) }),
    setPointerCapture() {},
  };
  makeZoomable(svg);
  const area = {
    closest: (selector) => (selector.split(',').some((one) => one.trim() === AREA.selector) ? area : null),
  };
  listeners.pointerdown({ button: 0, target: area, pointerId: 1, clientX: 0, clientY: 0 });
  listeners.pointermove({ pointerId: 1, clientX: 50, clientY: 0 });
  return names.has('is-panning');
}

test('a press on an area pans the view for a reader who may not change the areas', () => {
  assert.equal(pansFromAnArea([]), true);
});

test('a press on an area moves the area, not the view, where the area editor is set up', () => {
  assert.equal(pansFromAnArea(['lens-floor--editing-areas']), false);
});
