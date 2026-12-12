/*
 * Rack placement editor.
 *
 * Plain JavaScript against the SVG the server already rendered. There is no framework, no
 * build step and no second model of the floor: a rack's position lives in its data attributes
 * and its transform, and those are the only state the editor keeps.
 *
 * Nothing is written until Save. Every change is collected and sent as one batch through the
 * ordinary REST API, so the editor has no private endpoint and no permission of its own.
 *
 * The page keeps no view state: its hash is the layer form's `calibrate` request, not a view to
 * restore.
 */
import { setupAreas } from 'lens/areas';
import { errorText, readConfig, refusalText, requiredData, requiredElement, requiredNumber } from 'lens/core';
import { RACK } from 'lens/kinds';
import { setupLayers } from 'lens/layers';
import { fromScreen, makePlansZoomable } from 'lens/zoom';

const SVG_NS = 'http://www.w3.org/2000/svg';

/**
 * A rack drawn as the plan template draws one, centred on its origin, for the layout editor to
 * place: the cabinet, its front edge and its name, sized like the other names on `svg`.
 *
 * Built as nodes rather than as markup, so the name goes in as text: a rack name is free text
 * somebody types, and interpolated into `innerHTML` a rack named after an <img> tag would run its
 * onerror for everyone who opens the layout editor.
 * @param {SVGSVGElement} svg
 * @param {{ id: string, name: string, width: number, depth: number }} rack
 * @returns {SVGGElement}
 */
function drawRack(svg, { id, name, width, depth }) {
  /** @param {string} tag @param {Record<string, string | number>} attributes */
  const shape = (tag, attributes) => {
    const node = /** @type {SVGElement} */ (document.createElementNS(SVG_NS, tag));
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
    return node;
  };
  const group = /** @type {SVGGElement} */ (shape('g', { class: 'lens-rack', 'data-lens-kind': RACK.name }));
  Object.assign(group.dataset, { rackId: id, name, width: String(width), depth: String(depth) });
  group.appendChild(
    shape('rect', { class: 'lens-rack-body', x: -width / 2, y: -depth / 2, width, height: depth, rx: 4 })
  );
  group.appendChild(shape('rect', { class: 'lens-rack-front', x: -width / 2, y: -depth / 2, width, height: 7 }));
  const label = shape('text', {
    class: 'lens-rack-label',
    x: 0,
    y: 0,
    'dominant-baseline': 'middle',
    'text-anchor': 'middle',
  });
  const sibling = /** @type {SVGElement | null} */ (svg.querySelector('.lens-rack-label'));
  if (sibling?.style.fontSize) label.style.fontSize = sibling.style.fontSize;
  label.textContent = name;
  group.appendChild(label);
  return group;
}

// What a press on the plan does: select and drag a rack, put down the rack picked from the
// panel, work on the background layer being calibrated, or let a part such as the areas take it.
export const MODE = Object.freeze({ IDLE: 'idle', PLACING: 'placing', CALIBRATING: 'calibrating', PART: 'part' });
/** @typedef {typeof MODE[keyof typeof MODE]} Mode */

// What waits to be written for an object, and the edits that change it; a part saves its own
// objects by the same table as the racks.
export const INTENT = Object.freeze({ CREATE: 'create', UPDATE: 'update', DELETE: 'delete' });
/** @typedef {typeof INTENT[keyof typeof INTENT]} Intent */
export const EDIT = Object.freeze({ MOVE: 'move', REMOVE: 'remove', PLACE: 'place', SAVED: 'saved' });
/** @typedef {typeof EDIT[keyof typeof EDIT]} Edit */

/* The one table of how an edit changes what waits to be written for a rack or a part's object; null is nothing. */
/**
 * @param {Intent | null} current
 * @param {Edit} edit
 * @returns {Intent | null}
 */
export function nextIntent(current, edit) {
  switch (edit) {
    case EDIT.MOVE:
      // A rack placed in this session stays a create when it is moved again.
      return current === INTENT.CREATE ? INTENT.CREATE : INTENT.UPDATE;
    case EDIT.REMOVE:
      // Never saved, so there is nothing on the server to delete.
      return current === INTENT.CREATE ? null : INTENT.DELETE;
    case EDIT.PLACE:
      // A rack taken off in this session still has its placement on the server until Save,
      // so putting it back down moves that placement rather than creating a second one.
      return current === INTENT.DELETE ? INTENT.UPDATE : INTENT.CREATE;
    case EDIT.SAVED:
      return null;
  }
  throw new Error(`unknown edit: ${edit}`);
}

/**
 * A thing placed in this session can always be taken off again, since there is nothing on the
 * server to delete yet; a saved one needs the delete permission.
 * @param {Intent | null | undefined} current
 * @param {boolean} canDelete
 */
export function mayRemove(current, canDelete) {
  return canDelete || current === INTENT.CREATE;
}

/**
 * Something else on the floor that is edited here and saved with the racks, such as the
 * background layers. The editor keeps a part's snapshot for undo without reading it.
 * @typedef {object} EditorPart
 * @property {() => any} snapshot
 * @property {(state: any) => void} restore
 * @property {() => number} pending The number of its unsaved changes.
 * @property {(event: PointerEvent) => boolean} claims Takes a press on the plan while calibrating or in its own mode.
 * @property {() => void} leave Calibrating, or the part's own mode, has ended.
 * @property {(event: PointerEvent) => boolean} [press] Takes a press that no rack took, and says whether it was its own.
 * @property {() => void} [deselect] A rack was selected, and one thing is selected at a time.
 * @property {() => boolean} [removable] Whether what it has selected may be taken off with Remove.
 * @property {() => void} [remove] Takes off what it has selected.
 * @property {() => string} position The text for what it has selected.
 * @property {() => string} prompt What it asks the reader to do next, or ''.
 * @property {(failures: string[]) => Promise<void>} save
 */

/**
 * What the layers panel registers with.
 * @typedef {object} LayoutEditor
 * @property {SVGSVGElement} svg
 * @property {() => void} showPosition
 * @property {number} grid
 * @property {(event: MouseEvent) => DOMPoint} toRoom
 * @property {() => void} checkpoint
 * @property {() => void} refreshControls
 * @property {(method: string, url: string, body?: object) => Promise<any>} request
 * @property {(node: Element | null) => void} select
 * @property {() => boolean} editable
 * @property {typeof MODE} MODE
 * @property {(mode: Mode) => void} setMode
 * @property {typeof INTENT} INTENT
 * @property {typeof EDIT} EDIT
 * @property {(current: Intent | null, edit: Edit) => Intent | null} nextIntent
 * @property {(current: Intent | null | undefined, canDelete: boolean) => boolean} mayRemove
 * @property {(url: string, keyOf: (row: any) => string) => Promise<Map<string, number>>} placementIds
 * @property {(value: number) => number} snap
 * @property {(part: EditorPart) => void} addPart
 */

/**
 * @param {SVGSVGElement} svg
 * @param {import('contracts/editor_config').EditorConfig} config
 * @returns {LayoutEditor}
 */
function setupEditor(svg, config) {
  svg.classList.add('lens-floor--editing');

  const status = requiredElement(document, '[data-lens-status]');
  const saveButton = /** @type {HTMLButtonElement} */ (requiredElement(document, '[data-lens-save]'));
  const removeButton = /** @type {HTMLButtonElement} */ (requiredElement(document, '[data-lens-remove]'));
  const rotateButtons = /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll('[data-lens-rotate]'));
  const unplacedPanel = requiredElement(document, '[data-lens-unplaced]');

  const floorWidth = requiredNumber(svg, 'width');
  const floorDepth = requiredNumber(svg, 'depth');
  const grid = config.gridSize || 0;

  // What waits to be written for each rack, by rack id; a rack with no entry is unchanged.
  // Tracked per rack rather than as a list of edits, because a rack placed and then taken off
  // before saving cancels out.
  /** @type {Map<string, Intent>} */
  const pending = new Map();
  /** @type {Element | null} */
  let selected = null;
  /** @type {Mode} */
  let mode = MODE.IDLE;
  /** @typedef {{ id: string, name: string, node: HTMLElement }} PlacingRack */
  // The rack picked from the panel, there exactly while the mode is PLACING.
  /** @type {PlacingRack | null} */
  let pendingRack = null;

  // Editing waits while the layout is written, so no change lands between a request and the
  // moment its rack is marked saved.
  const SAVE = Object.freeze({ IDLE: 'idle', SAVING: 'saving' });
  /** @type {typeof SAVE[keyof typeof SAVE]} */
  let saveState = SAVE.IDLE;
  // What the last save or refusal said, kept on the status line until the next edit.
  /** @type {{ text: string, danger: boolean } | null} */
  let notice = null;

  const racksLayer = requiredElement(svg, '.lens-racks');
  const position = document.querySelector('[data-lens-position]');
  const undoButton = /** @type {HTMLButtonElement | null} */ (document.querySelector('[data-lens-undo]'));
  const redoButton = /** @type {HTMLButtonElement | null} */ (document.querySelector('[data-lens-redo]'));

  // Every rack drawn and every panel row made in this session, by rack id, on the page or off
  // it: undo puts back the element that was taken away, not a copy of it.
  /** @type {Map<string, Element>} */
  const rackNodes = new Map();
  svg.querySelectorAll(RACK.selector).forEach((node) => rackNodes.set(requiredData(node, 'rackId'), node));
  /** @type {Map<string, Element>} */
  const panelItems = new Map();
  unplacedPanel
    .querySelectorAll('[data-lens-rack]')
    .forEach((item) => panelItems.set(requiredData(item, 'lensRack'), item));

  /* ----------------------------------------------------------------------
   * Undo and redo
   *
   * A step is the whole layout as it stood before a change: where every rack on the floor is, and
   * what is waiting to be saved. Whole states rather than inverse operations, because a removal,
   * a placement and a move each touch the floor, the panel and the pending set, and one restore
   * that sets all three cannot leave them disagreeing. Saving empties both stacks: what is on
   * the server cannot be undone from here.
   * ------------------------------------------------------------------- */

  /** @typedef {{ placed: Map<string, Record<string, string>>, pending: Map<string, Intent>, parts: any[] }} Snapshot */
  /** @type {Snapshot[]} */
  const undone = [];
  /** @type {Snapshot[]} */
  const redone = [];
  /** @type {EditorPart[]} */
  const parts = [];
  // The rack and the time of the last arrow-key move, so a run of presses is one step.
  /** @type {{ id: string | null, at: number }} */
  let lastNudge = { id: null, at: 0 };

  /** @returns {Snapshot} */
  function snapshot() {
    /** @type {Snapshot['placed']} */
    const placed = new Map();
    svg.querySelectorAll(RACK.selector).forEach(function (node) {
      placed.set(requiredData(node, 'rackId'), {
        x: requiredData(node, 'x'),
        y: requiredData(node, 'y'),
        rotation: requiredData(node, 'rotation'),
      });
    });
    return { placed: placed, pending: new Map(pending), parts: parts.map((part) => part.snapshot()) };
  }

  /** @param {Snapshot} state */
  function restore(state) {
    rackNodes.forEach(function (node, rackId) {
      const at = state.placed.get(rackId);
      const item = panelItems.get(rackId);
      if (at) {
        Object.assign(node.dataset, at);
        applyTransform(node);
        if (!node.isConnected) racksLayer.appendChild(node);
        if (item) item.remove();
      } else {
        node.remove();
        if (item && !item.isConnected) unplacedPanel.prepend(item);
      }
      node.classList.toggle('is-dirty', state.pending.has(rackId));
    });
    notice = null;
    pending.clear();
    state.pending.forEach((intent, rackId) => pending.set(rackId, intent));
    // A rack or a location picked before the step undone may be back on the plan, so no pick outlives it.
    if (mode === MODE.PLACING || mode === MODE.PART) setMode(MODE.IDLE);
    parts.forEach((part, index) => part.restore(state.parts[index]));
    if (selected && !selected.isConnected) select(null);
    refreshControls();
  }

  // Called before every change, so the state it leaves behind is the one undo returns to.
  function checkpoint() {
    notice = null;
    undone.push(snapshot());
    redone.length = 0;
    lastNudge = { id: null, at: 0 };
  }

  function undo() {
    if (!undone.length) return;
    redone.push(snapshot());
    restore(/** @type {Snapshot} */ (undone.pop()));
  }

  function redo() {
    if (!redone.length) return;
    undone.push(snapshot());
    restore(/** @type {Snapshot} */ (redone.pop()));
  }

  /* Where the selected rack stands, in the numbers the placement stores. */
  function showPosition() {
    if (!position) return;
    if (!selected) {
      position.textContent = parts.map((part) => part.position()).find(Boolean) || '';
      return;
    }
    const rack = selected;
    /** @param {string} name */
    const cm = (name) => String(Math.round(requiredNumber(rack, name) * 10) / 10);
    position.textContent = `${rack.dataset.name || ''} · x ${cm('x')} cm · y ${cm('y')} cm · ${cm('rotation')}°`;
  }

  /** @param {number} value */
  function snap(value) {
    return grid > 0 ? Math.round(value / grid) * grid : Math.round(value * 10) / 10;
  }

  /**
   * @param {number} value
   * @param {number} half
   * @param {number} limit
   */
  function clamp(value, half, limit) {
    return Math.min(Math.max(value, half), limit - half);
  }

  /* Convert a pointer event to room coordinates. getScreenCTM accounts for the viewBox, the
     current page zoom and any scrolling, so this stays correct without tracking any of them. */
  /** @param {MouseEvent} event */
  function toRoom(event) {
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    return point.matrixTransform(fromScreen(svg));
  }

  /** @param {Element} node */
  function applyTransform(node) {
    const x = requiredNumber(node, 'x');
    const y = requiredNumber(node, 'y');
    const rotation = requiredNumber(node, 'rotation');
    node.setAttribute('transform', `translate(${x} ${y}) rotate(${rotation})`);
    // The text turns with the rack, so a rack that faces down the plan gets its text turned back.
    const upsideDown = rotation > 90 && rotation <= 270;
    node.querySelectorAll('text').forEach(function (text) {
      if (upsideDown) text.setAttribute('transform', 'rotate(180)');
      else text.removeAttribute('transform');
    });
  }

  /**
   * @param {string} rackId
   * @param {Edit} edit
   */
  function record(rackId, edit) {
    const next = nextIntent(pending.get(rackId) || null, edit);
    if (next) pending.set(rackId, next);
    else pending.delete(rackId);
  }

  /** @param {Element} node */
  function markMoved(node) {
    record(requiredData(node, 'rackId'), EDIT.MOVE);
    node.classList.add('is-dirty');
    refreshControls();
  }

  /* The only writer of `mode` and of the rack it places. Leaving a mode undoes what it showed, and
     a rack stays selected only while racks are what the plan edits. */
  /**
   * @param {Mode} next
   * @param {PlacingRack | null} [rack] The rack to place, given with PLACING and only with it.
   */
  function setMode(next, rack = null) {
    if ((next === MODE.PLACING) !== Boolean(rack)) {
      throw new Error(`netbox-spatial-lens: the ${next} mode ${rack ? 'places no rack' : 'needs a rack'}`);
    }
    if (next === mode && rack === pendingRack) return;
    const previous = mode;
    mode = next;
    pendingRack = rack;
    unplacedPanel.querySelectorAll('.is-selected').forEach((node) => node.classList.remove('is-selected'));
    if (rack) rack.node.classList.add('is-selected');
    const partsTook = previous === MODE.CALIBRATING || previous === MODE.PART;
    if (partsTook && next !== previous) parts.forEach((part) => part.leave());
    if (next !== MODE.IDLE) select(null);
    refreshControls();
  }

  /** @param {Element | null} node */
  function select(node) {
    if (selected) selected.classList.remove('is-selected');
    selected = node;
    if (node) node.classList.add('is-selected');
    // One thing is selected on the plan at a time, a rack or whatever a part selects.
    if (node) parts.forEach((part) => part.deselect?.());
    refreshControls();
  }

  function editable() {
    return saveState === SAVE.IDLE;
  }

  /** @param {typeof SAVE[keyof typeof SAVE]} next */
  function setSaveState(next) {
    saveState = next;
    svg.classList.toggle('lens-floor--saving', next === SAVE.SAVING);
    refreshControls();
  }

  function changeCount() {
    return parts.reduce((count, part) => count + part.pending(), pending.size);
  }

  function refreshControls() {
    const saving = !editable();
    const hasSelection = Boolean(selected);
    const changes = changeCount();
    // One Remove for the plan: the rack selected, or what a part has selected.
    const removable = selected
      ? mayRemove(pending.get(requiredData(selected, 'rackId')), config.canDelete)
      : parts.some((part) => part.removable?.());
    removeButton.disabled = saving || !removable;
    rotateButtons.forEach((b) => {
      b.disabled = saving || !hasSelection;
    });
    saveButton.disabled = saving || changes === 0;
    if (undoButton) undoButton.disabled = saving || undone.length === 0;
    if (redoButton) redoButton.disabled = saving || redone.length === 0;
    showPosition();
    writeStatus(changes);
  }

  /* The only writer of the status line: what the reader most needs now, from the state. */
  /** @param {number} changes */
  function writeStatus(changes) {
    const prompt = parts.map((part) => part.prompt()).find(Boolean);
    let line = { text: changes ? `${changes} unsaved change${changes === 1 ? '' : 's'}` : '', danger: false };
    if (!editable()) line = { text: 'Saving...', danger: false };
    else if (pendingRack) line = { text: `Click the floor to place ${pendingRack.name}`, danger: false };
    else if (prompt) line = { text: prompt, danger: false };
    else if (notice) line = notice;
    status.textContent = line.text;
    status.classList.toggle('text-danger', line.danger);
  }

  /* ----------------------------------------------------------------------
   * Dragging
   * ------------------------------------------------------------------- */

  /** @type {{ node: Element, offsetX: number, offsetY: number, moved: boolean } | null} */
  let drag = null;

  svg.addEventListener('pointerdown', function (event) {
    if (!editable()) return;
    if (mode === MODE.CALIBRATING || mode === MODE.PART) {
      parts.forEach((part) => part.claims(event));
      return;
    }
    const node = /** @type {Element} */ (event.target).closest(RACK.selector);
    if (!node) {
      if (pendingRack) placeRack(event, pendingRack);
      else parts.some((part) => part.press?.(event));
      return;
    }
    setMode(MODE.IDLE);
    event.preventDefault();
    select(node);
    const point = toRoom(event);
    drag = {
      node: node,
      // Remember where in the rack it was grabbed, so it does not jump to the cursor.
      offsetX: point.x - requiredNumber(node, 'x'),
      offsetY: point.y - requiredNumber(node, 'y'),
      moved: false,
    };
    node.classList.add('is-dragging');
    svg.setPointerCapture(event.pointerId);
  });

  svg.addEventListener('pointermove', function (event) {
    if (!drag) return;
    const point = toRoom(event);
    const node = drag.node;
    const halfW = requiredNumber(node, 'width') / 2;
    const halfD = requiredNumber(node, 'depth') / 2;

    if (!drag.moved) checkpoint();
    node.dataset.x = String(clamp(snap(point.x - drag.offsetX), halfW, floorWidth));
    node.dataset.y = String(clamp(snap(point.y - drag.offsetY), halfD, floorDepth));
    applyTransform(node);
    drag.moved = true;
    showPosition();
  });

  /** @param {PointerEvent} event */
  function endDrag(event) {
    if (!drag) return;
    drag.node.classList.remove('is-dragging');
    if (drag.moved) markMoved(drag.node);
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
    drag = null;
  }

  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  /* ----------------------------------------------------------------------
   * Rotate, remove, place
   * ------------------------------------------------------------------- */

  rotateButtons.forEach(function (button) {
    button.addEventListener('click', function () {
      if (!selected || !editable()) return;
      const by = requiredNumber(button, 'lensRotate');
      checkpoint();
      // Kept in [0, 360) because the model validates that range.
      const next = (requiredNumber(selected, 'rotation') + by + 360) % 360;
      selected.dataset.rotation = String(next);
      applyTransform(selected);
      markMoved(selected);
    });
  });

  removeButton.addEventListener('click', function () {
    if (removeButton.disabled || !editable()) return;
    if (!selected) {
      parts.find((part) => part.removable?.())?.remove?.();
      return;
    }
    const node = selected;
    const rackId = requiredData(node, 'rackId');
    checkpoint();
    record(rackId, EDIT.REMOVE);
    // The drawn label may be trimmed to fit its cabinet, so the name comes from the data
    // attribute that carries it whole; otherwise a rack put back on the panel keeps the
    // ellipsis, and is placed again under a name that is not its own.
    unplacedPanel.prepend(
      panelItems.get(rackId) ||
        unplacedItem(rackId, RACK.read(node).name, requiredData(node, 'width'), requiredData(node, 'depth'))
    );
    node.remove();
    select(null);
    refreshControls();
  });

  /**
   * @param {string} rackId
   * @param {string} name
   * @param {string} width
   * @param {string} depth
   */
  function unplacedItem(rackId, name, width, depth) {
    const item = document.createElement('div');
    item.className = 'lens-unplaced__item';
    item.dataset.lensRack = rackId;
    item.dataset.rackName = name;
    item.dataset.width = width;
    item.dataset.depth = depth;
    // textContent, not innerHTML. A rack name is free text somebody types, so putting it in
    // markup here would run whatever they typed, for everyone who opens the editor.
    const label = document.createElement('span');
    label.textContent = name;
    item.appendChild(label);
    panelItems.set(rackId, item);
    return item;
  }

  unplacedPanel.addEventListener('click', function (event) {
    const item = /** @type {Element} */ (event.target).closest('[data-lens-rack]');
    if (!item || !editable()) return;
    const rackId = requiredData(item, 'lensRack');
    // Placing a rack is a create, unless it was taken off in this session and goes back down.
    if (!config.canAdd && pending.get(rackId) !== INTENT.DELETE) {
      notice = { text: 'You may not place racks on this floor.', danger: true };
      return refreshControls();
    }
    if (pendingRack?.id === rackId) return setMode(MODE.IDLE);
    setMode(MODE.PLACING, {
      id: rackId,
      name: requiredData(item, 'rackName'),
      node: /** @type {HTMLElement} */ (item),
    });
  });

  /* A rack placed here is drawn at its own footprint, which the server resolved from the rack's
     outer dimensions and put on the panel item, so it is the size it will be after a reload. */
  /**
   * @param {MouseEvent} event
   * @param {PlacingRack} rack
   */
  function placeRack(event, rack) {
    const point = toRoom(event);
    const width = requiredNumber(rack.node, 'width');
    const depth = requiredNumber(rack.node, 'depth');
    checkpoint();
    // A rack that stood on the floor earlier in this session goes back as the element it was.
    const group = rackNodes.get(rack.id) || newRackNode(rack.id, rack.name, width, depth);
    group.classList.add('is-dirty');
    group.dataset.x = String(clamp(snap(point.x), width / 2, floorWidth));
    group.dataset.y = String(clamp(snap(point.y), depth / 2, floorDepth));
    group.dataset.rotation = '0';
    applyTransform(group);
    racksLayer.appendChild(group);

    record(rack.id, EDIT.PLACE);
    rack.node.remove();
    setMode(MODE.IDLE);
    select(group);
  }

  /**
   * @param {string} rackId
   * @param {string} name
   * @param {number} width
   * @param {number} depth
   */
  function newRackNode(rackId, name, width, depth) {
    const group = drawRack(svg, { id: rackId, name, width, depth });
    rackNodes.set(rackId, group);
    return group;
  }

  /* ----------------------------------------------------------------------
   * The keyboard
   *
   * The arrows move the selected rack by one grid step, or by one centimetre with Shift, which is
   * how a row is put in line without a steady hand. Ctrl + Z undoes and Ctrl + Shift + Z or
   * Ctrl + Y redoes; Cmd on a Mac.
   * ------------------------------------------------------------------- */

  /** @type {Record<string, [number, number]>} */
  const NUDGES = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  // Presses closer together than this, in milliseconds, are one step to undo.
  const NUDGE_RUN = 800;

  document.addEventListener('keydown', function (event) {
    const typing =
      event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]');
    if (typing || !editable()) return;

    if ((event.ctrlKey || event.metaKey) && !event.altKey) {
      const key = event.key.toLowerCase();
      if (key === 'z' || key === 'y') {
        event.preventDefault();
        if (key === 'y' || event.shiftKey) redo();
        else undo();
      }
      return;
    }

    const direction = NUDGES[event.key];
    if (!direction || !selected) return;
    event.preventDefault();
    const rackId = requiredData(selected, 'rackId');
    const now = Date.now();
    if (lastNudge.id !== rackId || now - lastNudge.at > NUDGE_RUN) checkpoint();
    lastNudge = { id: rackId, at: now };

    const step = event.shiftKey ? 1 : grid || 10;
    const halfW = requiredNumber(selected, 'width') / 2;
    const halfD = requiredNumber(selected, 'depth') / 2;
    selected.dataset.x = String(clamp(requiredNumber(selected, 'x') + direction[0] * step, halfW, floorWidth));
    selected.dataset.y = String(clamp(requiredNumber(selected, 'y') + direction[1] * step, halfD, floorDepth));
    applyTransform(selected);
    markMoved(selected);
  });

  if (undoButton) undoButton.addEventListener('click', () => editable() && undo());
  if (redoButton) redoButton.addEventListener('click', () => editable() && redo());

  /* ----------------------------------------------------------------------
   * Saving
   * ------------------------------------------------------------------- */

  /* NetBox sets CSRF_COOKIE_HTTPONLY, so document.cookie cannot see the token and the write
     comes back 403 "CSRF Failed". The hidden input Django renders is the readable copy. */
  function csrfToken() {
    const input = /** @type {HTMLInputElement | null} */ (document.querySelector('input[name="csrfmiddlewaretoken"]'));
    return input ? input.value : '';
  }

  /**
   * @param {string} method
   * @param {string} url
   * @param {object} [body]
   * @returns {Promise<any>}
   */
  async function request(method, url, body) {
    const response = await fetch(url, {
      method: method,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRFToken': csrfToken(),
      },
      credentials: 'same-origin',
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
      // A body that is not JSON, such as a server error page, has no reasons to give.
      const reasons = refusalText(await response.json().catch(() => null));
      throw new Error(reasons || `${method} ${url} returned ${response.status}`);
    }
    return response.status === 204 ? null : response.json();
  }

  /* The REST API keys a placement by its own id, not by the rack, so an update and a delete
     both need one. The whole floor is read in one request rather than one per rack: saving a
     row of twenty racks was forty round trips, half of them asking the same question twenty
     times. Read at save time rather than carried in the markup, which would go stale the
     moment somebody edited a placement in another tab.

     Paged, because a large hall can hold more placements than the API returns at once and a
     truncated map would report every rack past the first page as "no longer exists". */
  /**
   * The placements on this floor at `url`, by the id of what each places: a rack, or a part's object.
   * @param {string} url
   * @param {(row: any) => string} keyOf
   * @returns {Promise<Map<string, number>>}
   */
  async function readPlacementIds(url, keyOf) {
    /** @type {Map<string, number>} */
    const byKey = new Map();
    let next = `${url}?floor_id=${config.floorId}&limit=500`;
    while (next) {
      const page = await request('GET', next);
      page.results.forEach((/** @type {{ id: number }} */ row) => byKey.set(keyOf(row), row.id));
      next = page.next;
    }
    return byKey;
  }

  async function writeChanges() {
    // One read for the whole floor, before any write, so the loop below spends a request per
    // change rather than two.
    let placementIds;
    try {
      placementIds = await readPlacementIds(config.placementsUrl, (row) => String(row.rack.id));
    } catch (error) {
      console.error('netbox-spatial-lens could not read placements:', error);
      return { text: 'Could not read the current layout. See the console.', failed: true };
    }

    /** @type {string[]} */
    const failures = [];

    // A copy, because a change that is saved leaves `pending` inside the loop.
    for (const [rackId, intent] of Array.from(pending)) {
      // A rack to delete is no longer on the plan.
      const node = svg.querySelector(`${RACK.selector}[data-rack-id="${rackId}"]`);
      try {
        if (intent === INTENT.DELETE) {
          const id = placementIds.get(rackId);
          if (id !== undefined) await request('DELETE', `${config.placementsUrl}${id}/`);
        } else {
          if (!node) throw new Error('the rack is no longer on the plan');
          const placement = {
            x: requiredNumber(node, 'x'),
            y: requiredNumber(node, 'y'),
            rotation: requiredNumber(node, 'rotation'),
          };
          if (intent === INTENT.CREATE) {
            await request('POST', config.placementsUrl, { floor: config.floorId, rack: Number(rackId), ...placement });
          } else {
            const id = placementIds.get(rackId);
            if (id === undefined) throw new Error('placement no longer exists');
            await request('PATCH', `${config.placementsUrl}${id}/`, placement);
          }
        }
        // A second Save after a failure must not send a create twice: the API refuses it.
        record(rackId, EDIT.SAVED);
        if (node) node.classList.remove('is-dirty');
      } catch (error) {
        failures.push(`${rackId}: ${errorText(error)}`);
      }
    }

    for (const part of parts) await part.save(failures);

    if (failures.length) {
      console.error('netbox-spatial-lens could not save:', failures);
      // One failure fits on the status line; several are listed in the console.
      return {
        text: failures.length === 1 ? failures[0] : `${failures.length} changes failed. See the console.`,
        failed: true,
      };
    }
    return { text: 'Saved', failed: false };
  }

  saveButton.addEventListener('click', async function () {
    if (!editable()) return;
    undone.length = 0;
    redone.length = 0;
    setSaveState(SAVE.SAVING);
    let outcome = { text: 'The save stopped. See the console.', failed: true };
    try {
      outcome = await writeChanges();
    } finally {
      notice = { text: outcome.text, danger: outcome.failed };
      setSaveState(SAVE.IDLE);
    }
  });

  window.addEventListener('beforeunload', function (event) {
    if (changeCount()) event.preventDefault();
  });

  /** @type {LayoutEditor} */
  const editor = {
    svg: svg,
    showPosition: showPosition,
    grid: grid,
    toRoom: toRoom,
    checkpoint: checkpoint,
    refreshControls: refreshControls,
    request: request,
    select: select,
    editable: editable,
    MODE: MODE,
    setMode: setMode,
    INTENT: INTENT,
    EDIT: EDIT,
    nextIntent: nextIntent,
    mayRemove: mayRemove,
    placementIds: readPlacementIds,
    snap: snap,
    addPart: function (part) {
      parts.push(part);
      refreshControls();
    },
  };

  refreshControls();
  return editor;
}

/** The layout page: its plan made zoomable, the editor, then the background layers and the areas that register with it. */
export function startLayoutEditor() {
  makePlansZoomable();
  const svg = /** @type {SVGSVGElement | null} */ (document.querySelector('.lens-floor'));
  const config = readConfig('lens-editor-config');
  const editor = svg && config ? setupEditor(svg, config) : null;
  if (!editor) return;
  const panel = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-layers]'));
  if (panel) setupLayers(panel, editor);
  // Written only for a reader who may change the areas.
  const areasPanel = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-areas]'));
  const areasConfig = readConfig('lens-areas-config');
  if (areasPanel && areasConfig) setupAreas(areasPanel, editor, areasConfig);
}
