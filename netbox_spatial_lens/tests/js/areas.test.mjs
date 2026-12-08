// The area editor: what it puts down, how an outline changes, what it removes and what it saves.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { setupAreas } from 'lens/areas';
import { EDIT, INTENT, MODE, mayRemove, nextIntent } from 'lens/layout_editor';

/* Just enough of the DOM for areas.js: elements with classes, data attributes and children. */
class Element {
  constructor(tag, { classes = [], data = {} } = {}) {
    this.tagName = tag;
    this.attributes = {};
    this.children = [];
    this.parent = null;
    this.dataset = { ...data };
    this.listeners = {};
    this.textContent = '';
    this.disabled = false;
    const names = new Set(classes);
    this.classList = {
      add: (name) => names.add(name),
      remove: (name) => names.delete(name),
      contains: (name) => names.has(name),
      toggle: (name, on) => ((on ?? !names.has(name)) ? names.add(name) : names.delete(name)),
    };
  }

  setAttribute(name, value) {
    this.attributes[name] = String(value);
    if (name === 'class')
      String(value)
        .split(/\s+/)
        .forEach((c) => this.classList.add(c));
  }

  getAttribute(name) {
    return this.attributes[name] ?? null;
  }

  removeAttribute(name) {
    delete this.attributes[name];
  }

  appendChild(child) {
    child.remove();
    child.parent = this;
    this.children.push(child);
    return child;
  }

  prepend(child) {
    child.remove();
    child.parent = this;
    this.children.unshift(child);
  }

  remove() {
    if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this);
    this.parent = null;
  }

  get isConnected() {
    let node = this;
    while (node.parent) node = node.parent;
    return node.tagName === 'body';
  }

  matches(selector) {
    return selector.split(',').some((one) => {
      one = one.trim();
      if (one.startsWith('.')) return this.classList.contains(one.slice(1));
      const data = one.match(/^\[data-([\w-]+)(?:="([^"]*)")?\]$/);
      if (data) {
        const key = data[1].replace(/-(\w)/g, (_, c) => c.toUpperCase());
        return data[2] === undefined ? key in this.dataset : this.dataset[key] === data[2];
      }
      return this.tagName === one;
    });
  }

  closest(selector) {
    for (let node = this; node; node = node.parent) if (node.matches(selector)) return node;
    return null;
  }

  querySelectorAll(selector) {
    const found = [];
    const walk = (node) =>
      node.children.forEach((child) => {
        if (child.matches(selector)) found.push(child);
        walk(child);
      });
    walk(this);
    return found;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  addEventListener(type, handler) {
    this.listeners[type] ??= [];
    this.listeners[type].push(handler);
  }

  dispatch(type, event) {
    (this.listeners[type] || []).forEach((handler) => handler(event));
  }

  setPointerCapture() {}
  hasPointerCapture() {
    return false;
  }
  releasePointerCapture() {}
}

/* A 1000 by 800 cm floor with one saved area, Hall, and Annex waiting in the panel; `placements` is what the server holds, and `refuse` fails every write. */
function editor({ placements = [{ id: 71, location: { id: 7 } }], refuse = false, ...config } = {}) {
  const body = new Element('body');
  const svg = body.appendChild(new Element('svg', { data: { width: '1000', depth: '800', font: '20' } }));
  const layer = svg.appendChild(new Element('g', { classes: ['lens-areas'] }));
  const hall = layer.appendChild(
    new Element('g', {
      classes: ['lens-area'],
      data: { lensKind: 'area', locationId: '7', name: 'Hall' },
    })
  );
  const outline = hall.appendChild(new Element('polygon', { classes: ['lens-area-body'] }));
  outline.setAttribute('points', '100,100 300,100 300,300 100,300');
  const label = hall.appendChild(new Element('text', { classes: ['lens-area-label'] }));
  label.setAttribute('x', '200');
  label.setAttribute('y', '200');
  const panel = body.appendChild(new Element('div', { data: { lensAreas: '' } }));
  const list = panel.appendChild(new Element('div', { data: { lensAreaList: '' } }));
  const annex = list.appendChild(new Element('div', { data: { lensLocation: '9', locationName: 'Annex' } }));

  let part = null;
  let under = null;
  let mode = MODE.IDLE;
  const keys = [];
  const requests = [];
  const settings = {
    floorId: 1,
    placementsUrl: '/api/',
    canAdd: true,
    canDelete: true,
    maxCorners: 64,
    side: 100,
    ...config,
  };
  globalThis.document = {
    querySelector: (selector) => body.querySelector(selector),
    createElementNS: (_ns, tag) => new Element(tag),
    createElement: (tag) => new Element(tag),
    elementFromPoint: () => under,
    addEventListener: (type, handler) => type === 'keydown' && keys.push(handler),
  };
  const lensEditor = {
    svg,
    INTENT,
    EDIT,
    MODE,
    nextIntent,
    mayRemove,
    editable: () => true,
    select() {},
    refreshControls() {},
    // As the editor does: leaving calibrating, or the part's own mode, ends every part's own mode.
    setMode(next) {
      if ((mode === MODE.CALIBRATING || mode === MODE.PART) && next !== mode) part.leave();
      mode = next;
    },
    checkpoint() {},
    showPosition() {},
    snap: (value) => value,
    toRoom: (event) => ({ x: event.x, y: event.y }),
    async placementIds(url, keyOf) {
      requests.push(['GET', url]);
      return new Map(placements.map((row) => [keyOf(row), row.id]));
    },
    async request(method, url, body) {
      requests.push([method, url, body]);
      if (refuse) throw new Error(`${method} ${url} returned 400`);
      return { id: 90 };
    },
    addPart: (added) => (part = added),
  };
  setupAreas(panel, lensEditor, settings);
  const press = (target) => part.press({ button: 0, target, pointerId: 1, x: 0, y: 0, preventDefault() {} });
  const corners = (node) => node.querySelector('.lens-area-body').getAttribute('points').split(' ');
  return {
    part,
    svg,
    list,
    annex,
    hall,
    outline,
    label,
    press,
    corners,
    requests,
    pointAt: (node) => (under = node),
    pick: (row) => list.dispatch('click', { target: row }),
    calibrate: () => (mode = MODE.CALIBRATING),
    key: (key) => keys.forEach((handler) => handler({ key, target: null, preventDefault() {} })),
    rows: () => list.querySelectorAll('[data-lens-location]').map((row) => row.dataset.lensLocation),
    drag(target, x, y) {
      press(target);
      svg.dispatch('pointermove', { x, y });
      svg.dispatch('pointerup', { pointerId: 1 });
    },
  };
}

/** A press on the plan at `x`, `y`. */
const at = (x, y) => ({ button: 0, x, y, preventDefault() {} });

test('a new area fits on the floor, at the size the page gives', () => {
  const page = editor({ side: 50 });
  page.pick(page.annex);
  page.part.claims(at(990, 790));
  const placed = page.svg.querySelectorAll('.lens-area').find((node) => node.dataset.locationId === '9');
  for (const corner of page.corners(placed)) {
    const [x, y] = corner.split(',').map(Number);
    assert.ok(x >= 0 && x <= 1000 && y >= 0 && y <= 800, corner);
  }
  assert.equal(page.corners(placed)[1], '1000,750');
});

test('a double click on an edge adds no corner beyond the most an outline takes', () => {
  const page = editor({ maxCorners: 6 });
  page.press(page.outline);
  page.pointAt(page.outline);
  for (let i = 0; i < 5; i++) page.svg.dispatch('dblclick', { clientX: 0, clientY: 0, x: 200, y: 100 });
  assert.equal(page.corners(page.hall).length, 6);
  assert.match(page.part.position(), /most/);
});

test('a reader who may not delete may remove an area until it is saved', async () => {
  const page = editor({ canDelete: false });
  page.pick(page.annex);
  page.part.claims(at(500, 400));
  assert.equal(page.part.removable(), true);
  await page.part.save([]);
  assert.equal(page.part.removable(), false);
});

test('a reader who may not add picks no location, but may put back one taken off before the save', () => {
  const page = editor({ canAdd: false });
  page.pick(page.annex);
  assert.equal(page.part.claims(at(500, 400)), false);
  page.press(page.outline);
  page.part.remove();
  page.pick(page.list.querySelectorAll('[data-lens-location]').find((row) => row.dataset.lensLocation === '7'));
  assert.equal(page.part.claims(at(500, 400)), true);
});

test('Remove takes the selected area back to the panel, and undo puts it back on the plan', () => {
  const page = editor();
  const before = page.part.snapshot();
  page.press(page.outline);
  page.part.remove();
  assert.equal(page.hall.isConnected, false);
  assert.ok(page.rows().includes('7'));
  page.part.restore(before);
  assert.equal(page.hall.isConnected, true);
  assert.ok(!page.rows().includes('7'));
  assert.equal(page.part.pending(), 0);
});

test('a second click on the location picked keeps it picked', () => {
  const page = editor();
  page.pick(page.annex);
  page.pick(page.annex);
  assert.equal(page.part.claims(at(500, 400)), true);
});

test('Escape lets go of the location picked', () => {
  const page = editor();
  page.pick(page.annex);
  page.key('Escape');
  assert.equal(page.part.prompt(), '');
  assert.equal(page.part.claims(at(500, 400)), false);
});

test('a location picked while a layer is calibrated stays picked', () => {
  const page = editor();
  page.calibrate();
  page.pick(page.annex);
  assert.equal(page.part.claims(at(500, 400)), true);
});

test('a moved area is saved to the placement the server holds now, not the one the page was drawn with', async () => {
  const page = editor({ placements: [{ id: 72, location: { id: 7 } }] });
  page.drag(page.outline, 100, 50);
  await page.part.save([]);
  assert.deepEqual(page.requests.at(-1), [
    'PATCH',
    '/api/72/',
    {
      points: [
        [200, 150],
        [400, 150],
        [400, 350],
        [200, 350],
      ],
    },
  ]);
});

test('a removed area is deleted at the placement the server holds now', async () => {
  const page = editor({ placements: [{ id: 72, location: { id: 7 } }] });
  page.press(page.outline);
  page.part.remove();
  await page.part.save([]);
  assert.deepEqual(page.requests.at(-1), ['DELETE', '/api/72/', undefined]);
});

test('an area the server refuses stays to be saved, and the failure names it', async () => {
  const page = editor({ refuse: true });
  page.pick(page.annex);
  page.part.claims(at(500, 400));
  const failures = [];
  await page.part.save(failures);
  assert.equal(page.part.pending(), 1);
  assert.match(failures[0], /Annex/);
});

test('the area editor marks the plan, so a press on an area moves the area rather than the view', () => {
  const page = editor();
  assert.ok(page.svg.classList.contains('lens-floor--editing-areas'));
});

test('a moved area carries its name in its middle, and undo puts the name back where the page drew it', () => {
  const page = editor();
  const before = page.part.snapshot();
  page.press(page.outline);
  page.svg.dispatch('pointermove', { x: 100, y: 50 });
  assert.equal(page.label.getAttribute('transform'), 'translate(100 50)');
  // A name the page set beside the area loses its leader, which pointed at the old outline.
  assert.ok(page.hall.classList.contains('is-reshaped'));
  page.part.restore(before);
  assert.equal(page.label.getAttribute('transform'), null);
  assert.ok(!page.hall.classList.contains('is-reshaped'));
});

test('a new area shows its name in its middle', () => {
  const page = editor();
  page.pick(page.annex);
  page.part.claims(at(500, 400));
  const placed = page.svg.querySelectorAll('.lens-area').find((node) => node.dataset.locationId === '9');
  const name = placed.querySelector('.lens-area-label');
  assert.equal(name.textContent, 'Annex');
  assert.equal(name.getAttribute('transform'), 'translate(500 400)');
});

test('a location picked before an undo put its area back cannot replace that area', () => {
  const page = editor();
  const before = page.part.snapshot();
  page.press(page.outline);
  page.part.remove();
  const row = page.list.querySelectorAll('[data-lens-location]').find((item) => item.dataset.lensLocation === '7');
  page.pick(row);
  page.part.restore(before);
  page.part.claims(at(800, 600));
  assert.deepEqual(page.corners(page.hall), ['100,100', '300,100', '300,300', '100,300']);
  assert.equal(page.part.pending(), 0);
});

test('a double click inside an area, away from its edges, adds no corner', () => {
  const page = editor();
  page.press(page.outline);
  page.pointAt(page.outline);
  page.svg.dispatch('dblclick', { clientX: 0, clientY: 0, x: 200, y: 200 });
  assert.equal(page.corners(page.hall).length, 4);
});

test('a double click just inside an edge adds the corner on the edge', () => {
  const page = editor();
  page.press(page.outline);
  page.pointAt(page.outline);
  page.svg.dispatch('dblclick', { clientX: 0, clientY: 0, x: 200, y: 104 });
  assert.deepEqual(page.corners(page.hall), ['100,100', '200,100', '300,100', '300,300', '100,300']);
});
