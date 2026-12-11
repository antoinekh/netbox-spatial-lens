/*
 * The locations on a floor, in the layout editor: put one down, move it, reshape it, take it off.
 * A part of the editor (see layout_editor.js), saved and undone with the racks; an area's corners
 * live only in its polygon's `points`.
 */
import { errorText, requiredData, requiredElement, requiredNumber } from 'lens/core';
import { AREA } from 'lens/kinds';

const SVG_NS = 'http://www.w3.org/2000/svg';

/** @typedef {[number, number]} Corner */
/** @typedef {import('lens/layout_editor').Intent} Intent */
/** @typedef {import('lens/layout_editor').Edit} Edit */

/** @param {number} value */
const round = (value) => Math.round(value * 10) / 10;

/**
 * @param {string} pair A corner as `points` writes it, `x,y`.
 * @returns {Corner}
 */
function cornerOf(pair) {
  const [x = 0, y = 0] = pair.split(',').map(Number);
  return [x, y];
}

/**
 * The edge nearest the point: the index of the corner that starts it, its point nearest, and how far that is.
 * @param {Corner[]} corners
 * @param {{ x: number, y: number }} point
 * @returns {{ index: number, at: Corner, distance: number }}
 */
function nearestEdge(corners, point) {
  /** @type {{ index: number, at: Corner, distance: number }} */
  let best = { index: 0, at: [0, 0], distance: Infinity };
  corners.forEach(function (a, index) {
    const b = corners[(index + 1) % corners.length];
    const length = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 || 1;
    const along = ((point.x - a[0]) * (b[0] - a[0]) + (point.y - a[1]) * (b[1] - a[1])) / length;
    const t = Math.max(0, Math.min(1, along));
    /** @type {Corner} */
    const at = [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])];
    const distance = Math.hypot(point.x - at[0], point.y - at[1]);
    if (distance < best.distance) best = { index, at, distance };
  });
  return best;
}

/**
 * The middle of an outline's bounds, where its name waits while the area is worked on.
 * @param {Corner[]} corners
 * @returns {Corner}
 */
function middleOf(corners) {
  const xs = corners.map((c) => c[0]);
  const ys = corners.map((c) => c[1]);
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
}

/**
 * The areas panel of the layout page, registered with the editor as one of its parts.
 * @param {HTMLElement} panel `[data-lens-areas]`.
 * @param {import('lens/layout_editor').LayoutEditor} editor
 * @param {import('contracts/areas_config').AreasConfig} config
 */
export function setupAreas(panel, editor, config) {
  const svg = editor.svg;
  const floorWidth = requiredNumber(svg, 'width');
  const floorDepth = requiredNumber(svg, 'depth');
  const { INTENT, EDIT } = editor;

  const layer = requiredElement(svg, '.lens-areas');
  const list = requiredElement(panel, '[data-lens-area-list]');
  // Set up only for a reader who may change the areas, so only then does a press on one drag it rather than the view.
  svg.classList.add('lens-floor--editing-areas');

  // Every area and panel row made in this session, by location id, so undo puts back the same element.
  /** @type {Map<string, Element>} */
  const nodes = new Map();
  layer.querySelectorAll(AREA.selector).forEach((node) => nodes.set(requiredData(node, 'locationId'), node));
  /** @type {Map<string, HTMLElement>} */
  const items = new Map();
  list
    .querySelectorAll('[data-lens-location]')
    .forEach((item) => items.set(requiredData(item, 'lensLocation'), /** @type {HTMLElement} */ (item)));

  // What waits to be written for each location; none is unchanged.
  /** @type {Map<string, Intent>} */
  const pending = new Map();
  /** @type {Element | null} */
  let selected = null;
  // The location picked from the panel, there exactly while the editor is in the part's mode.
  /** @type {{ id: string, name: string, item: HTMLElement } | null} */
  let placing = null;
  /** @type {{ node: Element, corner: number | null, from: DOMPoint, corners: Corner[], moved: boolean } | null} */
  let drag = null;
  /** @type {Element | null} */
  let handles = null;

  /** @param {number} x */
  const clampX = (x) => Math.min(Math.max(x, 0), floorWidth);
  /** @param {number} y */
  const clampY = (y) => Math.min(Math.max(y, 0), floorDepth);
  // In room units, so a corner is as easy to hit at any size of floor.
  const handleRadius = () => Number.parseFloat(svg.dataset.font || '20') * 0.35;

  /** @param {Element} node */
  function polygonOf(node) {
    return requiredElement(node, '.lens-area-body');
  }

  /**
   * @param {Element} node
   * @returns {Corner[]}
   */
  function cornersOf(node) {
    return (polygonOf(node).getAttribute('points') || '').trim().split(/\s+/).map(cornerOf);
  }

  /** @param {Corner[]} corners */
  const pointsOf = (corners) => corners.map(([x, y]) => `${round(x)},${round(y)}`).join(' ');

  // The outline each area was drawn with, since the page placed its name clear of the racks for that outline only.
  /** @type {Map<Element, string>} */
  const drawn = new Map();
  nodes.forEach((node) => drawn.set(node, pointsOf(cornersOf(node))));

  /* The only writer of an area's corners: an outline other than the one drawn carries its name in its middle, since the page placed the name for the drawn outline only. */
  /**
   * @param {Element} node
   * @param {Corner[]} corners
   */
  function setCorners(node, corners) {
    const points = pointsOf(corners);
    polygonOf(node).setAttribute('points', points);
    const reshaped = points !== drawn.get(node);
    node.classList.toggle('is-reshaped', reshaped);
    const name = requiredElement(node, '.lens-area-label');
    const [x, y] = middleOf(corners);
    const shift = `translate(${round(x - Number(name.getAttribute('x')))} ${round(y - Number(name.getAttribute('y')))})`;
    if (reshaped) name.setAttribute('transform', shift);
    else name.removeAttribute('transform');
    if (node === selected) drawHandles();
  }

  function drawHandles() {
    if (handles) handles.remove();
    handles = null;
    if (!selected?.isConnected) return;
    const group = document.createElementNS(SVG_NS, 'g');
    group.setAttribute('class', 'lens-area-handles');
    const radius = handleRadius();
    cornersOf(selected).forEach(function ([x, y], index) {
      const handle = document.createElementNS(SVG_NS, 'circle');
      handle.setAttribute('class', 'lens-area-handle');
      handle.setAttribute('cx', String(x));
      handle.setAttribute('cy', String(y));
      handle.setAttribute('r', String(radius));
      handle.dataset.corner = String(index);
      group.appendChild(handle);
    });
    svg.appendChild(group);
    handles = group;
  }

  /** @param {Element | null} node */
  function select(node) {
    if (selected) selected.classList.remove('is-selected');
    selected = node;
    if (node) {
      node.classList.add('is-selected');
      // One thing is selected on the plan at a time.
      editor.select(null);
    }
    drawHandles();
    editor.refreshControls();
  }

  /**
   * @param {string} id
   * @param {Edit} edit
   */
  function record(id, edit) {
    const next = editor.nextIntent(pending.get(id) || null, edit);
    if (next) pending.set(id, next);
    else pending.delete(id);
    const node = nodes.get(id);
    if (node) node.classList.toggle('is-dirty', pending.has(id));
  }

  /* The only writer of `placing` and of its row's mark; the editor's mode decides when a pick ends. */
  /** @param {{ id: string, name: string, item: HTMLElement } | null} location */
  function pick(location) {
    list.querySelectorAll('.is-selected').forEach((other) => other.classList.remove('is-selected'));
    placing = location;
    if (location) location.item.classList.add('is-selected');
  }

  list.addEventListener('click', function (event) {
    const target = /** @type {Element} */ (event.target);
    const item = /** @type {HTMLElement | null} */ (target.closest('[data-lens-location]'));
    if (!item || !editor.editable()) return;
    const id = requiredData(item, 'lensLocation');
    if (!config.canAdd && pending.get(id) !== INTENT.DELETE) return;
    // First, since leaving calibrating ends every part's own mode, a pick too.
    editor.setMode(editor.MODE.PART);
    // The row clicked, never a toggle, so a double click on it keeps it picked.
    pick({ id: id, name: requiredData(item, 'locationName'), item: item });
    editor.refreshControls();
  });

  document.addEventListener('keydown', function (event) {
    // A second click on a row keeps it picked, so Escape is how a pick ends without putting it down.
    if (event.key === 'Escape' && placing) editor.setMode(editor.MODE.IDLE);
  });

  /* A new area is a square of the side the page gives, centred where the plan was clicked and kept on the floor. */
  /**
   * @param {MouseEvent} event
   * @param {{ id: string, name: string, item: HTMLElement }} location
   */
  function putDown(event, location) {
    const point = editor.toRoom(event);
    const side = config.side;
    const x = Math.min(Math.max(editor.snap(point.x - side / 2), 0), floorWidth - side);
    const y = Math.min(Math.max(editor.snap(point.y - side / 2), 0), floorDepth - side);
    const id = location.id;
    editor.checkpoint();
    const node = nodes.get(id) || newNode(id, location.name);
    setCorners(node, [
      [x, y],
      [x + side, y],
      [x + side, y + side],
      [x, y + side],
    ]);
    layer.appendChild(node);
    location.item.remove();
    record(id, EDIT.PLACE);
    editor.setMode(editor.MODE.IDLE);
    select(node);
  }

  /**
   * @param {string} id
   * @param {string} name
   */
  function newNode(id, name) {
    const node = document.createElementNS(SVG_NS, 'g');
    node.setAttribute('class', 'lens-area');
    node.setAttribute('data-lens-kind', AREA.name);
    node.dataset.locationId = id;
    node.dataset.name = name;
    const body = document.createElementNS(SVG_NS, 'polygon');
    body.setAttribute('class', 'lens-area-body');
    node.appendChild(body);
    // At the origin, so the shift that setCorners gives it is the middle of the outline.
    const label = document.createElementNS(SVG_NS, 'text');
    label.setAttribute('class', 'lens-area-label');
    label.setAttribute('x', '0');
    label.setAttribute('y', '0');
    label.setAttribute('dominant-baseline', 'middle');
    label.setAttribute('text-anchor', 'middle');
    label.textContent = name;
    node.appendChild(label);
    nodes.set(id, node);
    return node;
  }

  /**
   * @param {string} id
   * @param {string} name
   */
  function panelItem(id, name) {
    const item = document.createElement('div');
    item.className = 'lens-unplaced__item';
    item.dataset.lensLocation = id;
    item.dataset.locationName = name;
    const label = document.createElement('span');
    label.textContent = name;
    item.appendChild(label);
    items.set(id, item);
    return item;
  }

  /* Back to the panel, through the editor's one Remove, which asks `removable` first. */
  function remove() {
    if (!selected) return;
    const node = selected;
    const id = requiredData(node, 'locationId');
    editor.checkpoint();
    record(id, EDIT.REMOVE);
    list.prepend(items.get(id) || panelItem(id, requiredData(node, 'name')));
    node.remove();
    select(null);
  }

  /** @param {PointerEvent} event */
  function press(event) {
    if (event.button !== 0 || !editor.editable()) return false;
    const target = /** @type {Element} */ (event.target);
    const handle = target.closest('.lens-area-handle');
    const node = handle ? selected : target.closest(AREA.selector);
    if (!node) {
      select(null);
      return false;
    }
    event.preventDefault();
    if (node !== selected) select(node);
    drag = {
      node: node,
      corner: handle ? requiredNumber(handle, 'corner') : null,
      from: editor.toRoom(event),
      corners: cornersOf(node),
      moved: false,
    };
    svg.setPointerCapture(event.pointerId);
    return true;
  }

  svg.addEventListener('pointermove', function (event) {
    if (!drag) return;
    const point = editor.toRoom(event);
    if (!drag.moved) editor.checkpoint();
    drag.moved = true;
    /** @type {Corner[]} */
    let corners;
    if (drag.corner !== null) {
      corners = drag.corners.map(([x, y]) => [x, y]);
      corners[drag.corner] = [clampX(editor.snap(point.x)), clampY(editor.snap(point.y))];
    } else {
      // The whole outline moves, and stops at the walls rather than leaving a corner outside.
      const xs = drag.corners.map((c) => c[0]);
      const ys = drag.corners.map((c) => c[1]);
      const dx = Math.min(Math.max(editor.snap(point.x - drag.from.x), -Math.min(...xs)), floorWidth - Math.max(...xs));
      const dy = Math.min(Math.max(editor.snap(point.y - drag.from.y), -Math.min(...ys)), floorDepth - Math.max(...ys));
      corners = drag.corners.map(([x, y]) => [x + dx, y + dy]);
    }
    setCorners(drag.node, corners);
    editor.showPosition();
  });

  /** @param {PointerEvent} event */
  function endDrag(event) {
    if (!drag) return;
    if (drag.moved) record(requiredData(drag.node, 'locationId'), EDIT.MOVE);
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
    drag = null;
    editor.refreshControls();
  }

  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  /* A double click on a corner takes it away, down to three; on an edge it adds one there. */
  svg.addEventListener('dblclick', function (event) {
    if (!selected || !editor.editable()) return;
    const corners = cornersOf(selected);
    // The press captured the pointer, so what lies under it is asked of the document.
    const under = document.elementFromPoint(event.clientX, event.clientY);
    const handle = under?.closest('.lens-area-handle');
    if (handle) {
      if (corners.length <= 3) return;
      editor.checkpoint();
      corners.splice(requiredNumber(handle, 'corner'), 1);
    } else if (under && under.closest(AREA.selector) === selected) {
      const edge = nearestEdge(corners, editor.toRoom(event));
      // Within a handle's reach of an edge only, so a double click in the middle of the area changes nothing.
      if (edge.distance > handleRadius() || corners.length >= config.maxCorners) return;
      editor.checkpoint();
      corners.splice(edge.index + 1, 0, edge.at);
    } else {
      return;
    }
    setCorners(selected, corners);
    record(requiredData(selected, 'locationId'), EDIT.MOVE);
    editor.refreshControls();
  });

  /** @param {string[]} failures */
  async function save(failures) {
    if (!pending.size) return;
    // Read at save time, as the racks' are, since a placement may have changed in another tab since the page was drawn.
    let placements;
    try {
      placements = await editor.placementIds(config.placementsUrl, (row) => String(row.location.id));
    } catch (error) {
      failures.push(`locations: ${errorText(error)}`);
      return;
    }
    for (const [id, intent] of Array.from(pending)) {
      // Every location with a pending write has its area in `nodes`, on the plan or off it.
      const node = /** @type {Element} */ (nodes.get(id));
      const placement = placements.get(id);
      try {
        if (intent === INTENT.CREATE) {
          const points = cornersOf(node);
          await editor.request('POST', config.placementsUrl, { floor: config.floorId, location: Number(id), points });
        } else if (intent === INTENT.UPDATE) {
          if (placement === undefined) throw new Error('placement no longer exists');
          await editor.request('PATCH', `${config.placementsUrl}${placement}/`, { points: cornersOf(node) });
        } else if (intent === INTENT.DELETE && placement !== undefined) {
          await editor.request('DELETE', `${config.placementsUrl}${placement}/`);
        }
        record(id, EDIT.SAVED);
      } catch (error) {
        failures.push(`location ${requiredData(node, 'name')}: ${errorText(error)}`);
      }
    }
  }

  editor.addPart({
    snapshot: function () {
      /** @type {Map<string, Corner[] | null>} */
      const areas = new Map();
      nodes.forEach((node, id) => areas.set(id, node.isConnected ? cornersOf(node) : null));
      return { areas, pending: new Map(pending) };
    },

    /** @param {{ areas: Map<string, Corner[] | null>, pending: Map<string, Intent> }} state */
    restore: function (state) {
      pending.clear();
      state.pending.forEach((intent, id) => pending.set(id, intent));
      nodes.forEach(function (node, id) {
        const corners = state.areas.get(id);
        const item = items.get(id);
        if (corners) {
          setCorners(node, corners);
          if (!node.isConnected) layer.appendChild(node);
          if (item) item.remove();
        } else {
          node.remove();
          if (item && !item.isConnected) list.prepend(item);
        }
        node.classList.toggle('is-dirty', pending.has(id));
      });
      if (selected && !selected.isConnected) select(null);
      else drawHandles();
    },

    pending: () => pending.size,

    claims: function (event) {
      if (!placing || event.button !== 0) return false;
      // A location is on a floor once: an undo may have put back the area of the one picked.
      if (nodes.get(placing.id)?.isConnected) {
        editor.setMode(editor.MODE.IDLE);
        return false;
      }
      event.preventDefault();
      putDown(event, placing);
      return true;
    },

    leave: () => pick(null),

    press: press,
    deselect: () => {
      if (selected) select(null);
    },
    prompt: () => (placing ? `Click the plan to place ${placing.name}, or press Escape to cancel` : ''),
    removable: function () {
      return selected !== null && editor.mayRemove(pending.get(requiredData(selected, 'locationId')), config.canDelete);
    },
    remove: remove,

    position: function () {
      if (!selected) return '';
      const count = cornersOf(selected).length;
      const most = count >= config.maxCorners ? ', the most an outline takes' : '';
      return `${requiredData(selected, 'name')} · ${count} corners${most}`;
    },

    save: save,
  });
}
