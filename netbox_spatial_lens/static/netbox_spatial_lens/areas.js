/*
 * The locations on a floor, in the layout editor: put one down, move it, reshape it, take it off.
 *
 * A part of the editor (see editor.js), saved with the racks in one Save and undone with them.
 * An area is the outline of a location on the plan: a building on a site plan, a storey on a
 * building's section, a room on a storey. Its corners live in its polygon's `points`, and the
 * polygon is the only state this file keeps of it, as a rack's position lives in its data.
 *
 * Pick a location under Locations, then click the plan: it goes down as a rectangle. Drag an area
 * to move it, drag a corner to reshape it. Double-click an edge to add a corner there, and a
 * corner to take it away. Remove takes the selected area off the plan.
 */
(function () {
  'use strict';

  const editor = window.lensEditor;
  const panel = document.querySelector('[data-lens-areas]');
  if (!editor || !panel) return;

  const config = JSON.parse(document.getElementById('lens-areas-config').textContent);
  const svg = editor.svg;
  const svgNS = 'http://www.w3.org/2000/svg';
  const floorWidth = parseFloat(svg.dataset.width);
  const floorDepth = parseFloat(svg.dataset.depth);
  const { INTENT, EDIT } = editor;

  const layer = svg.querySelector('.lens-areas');
  const list = panel.querySelector('[data-lens-area-list]');
  const removeButton = panel.querySelector('[data-lens-area-remove]');

  // Every area drawn and every panel row made in this session, by location id, on the plan or off
  // it: undo puts back the element that was taken away.
  const nodes = new Map();
  layer.querySelectorAll('.lens-area').forEach((node) => nodes.set(node.dataset.locationId, node));
  const items = new Map();
  list.querySelectorAll('[data-lens-location]').forEach((item) => items.set(item.dataset.lensLocation, item));
  // The placement behind each saved area, by location id: what an update and a delete address.
  const ids = new Map();
  nodes.forEach((node, id) => ids.set(id, node.dataset.areaId));

  // What waits to be written for each location; none is unchanged.
  const pending = new Map();
  let selected = null;
  let placing = null; // { id, name, item }, the location picked from the panel
  let drag = null;
  let handles = null;

  /* ----------------------------------------------------------------------
   * Corners
   * ------------------------------------------------------------------- */

  function polygonOf(node) {
    return node.querySelector('.lens-area-body');
  }

  function cornersOf(node) {
    return polygonOf(node)
      .getAttribute('points')
      .trim()
      .split(/\s+/)
      .map((pair) => pair.split(',').map(Number));
  }

  const round = (value) => Math.round(value * 10) / 10;
  const clampX = (x) => Math.min(Math.max(x, 0), floorWidth);
  const clampY = (y) => Math.min(Math.max(y, 0), floorDepth);

  /* Write the corners back, and move the name to the middle of the outline. The server puts it at
     the centre of the area when the plan is drawn; the middle of the corners is near enough while
     dragging. */
  function setCorners(node, corners) {
    polygonOf(node).setAttribute('points', corners.map(([x, y]) => `${round(x)},${round(y)}`).join(' '));
    const label = node.querySelector('.lens-area-label');
    const xs = corners.map((c) => c[0]);
    const ys = corners.map((c) => c[1]);
    label.setAttribute('x', round((Math.min(...xs) + Math.max(...xs)) / 2));
    label.setAttribute('y', round((Math.min(...ys) + Math.max(...ys)) / 2));
    if (node === selected) drawHandles();
  }

  function drawHandles() {
    if (handles) handles.remove();
    handles = null;
    if (!selected || !selected.isConnected) return;
    handles = document.createElementNS(svgNS, 'g');
    handles.setAttribute('class', 'lens-area-handles');
    const radius = parseFloat(svg.dataset.font || 20) * 0.35;
    cornersOf(selected).forEach(function ([x, y], index) {
      const handle = document.createElementNS(svgNS, 'circle');
      handle.setAttribute('class', 'lens-area-handle');
      handle.setAttribute('cx', x);
      handle.setAttribute('cy', y);
      handle.setAttribute('r', radius);
      handle.dataset.corner = index;
      handles.appendChild(handle);
    });
    svg.appendChild(handles);
  }

  /* ----------------------------------------------------------------------
   * Selection and pending changes
   * ------------------------------------------------------------------- */

  function select(node) {
    if (selected) selected.classList.remove('is-selected');
    selected = node;
    if (node) {
      node.classList.add('is-selected');
      // One thing is selected on the plan at a time.
      editor.select(null);
    }
    drawHandles();
    removeButton.disabled = !node || !removable(node);
    editor.refreshControls();
  }

  function removable(node) {
    return config.canDelete || pending.get(node.dataset.locationId) === INTENT.CREATE;
  }

  function record(id, edit) {
    const next = editor.nextIntent(pending.get(id) || null, edit);
    if (next) pending.set(id, next);
    else pending.delete(id);
    const node = nodes.get(id);
    if (node) node.classList.toggle('is-dirty', pending.has(id));
  }

  /* ----------------------------------------------------------------------
   * Putting a location down
   * ------------------------------------------------------------------- */

  list.addEventListener('click', function (event) {
    const item = event.target.closest('[data-lens-location]');
    if (!item || !editor.editable()) return;
    const id = item.dataset.lensLocation;
    if (!config.canAdd && pending.get(id) !== INTENT.DELETE) return;
    if (placing && placing.id === id) return editor.setMode(editor.MODE.IDLE);
    list.querySelectorAll('.is-selected').forEach((other) => other.classList.remove('is-selected'));
    item.classList.add('is-selected');
    editor.setMode(editor.MODE.PART);
    placing = { id: id, name: item.dataset.locationName, item: item };
    editor.refreshControls();
  });

  /* A new area is a rectangle a sixth of the floor's smaller side, centred where the plan was
     clicked and kept on the floor. */
  function putDown(event) {
    const point = editor.toRoom(event);
    const side = Math.max(100, Math.min(floorWidth, floorDepth) / 6);
    const x = Math.min(Math.max(editor.snap(point.x - side / 2), 0), floorWidth - side);
    const y = Math.min(Math.max(editor.snap(point.y - side / 2), 0), floorDepth - side);
    const id = placing.id;
    editor.checkpoint();
    const node = nodes.get(id) || newNode(id, placing.name);
    setCorners(node, [
      [x, y],
      [x + side, y],
      [x + side, y + side],
      [x, y + side],
    ]);
    layer.appendChild(node);
    placing.item.remove();
    record(id, EDIT.PLACE);
    editor.setMode(editor.MODE.IDLE);
    select(node);
  }

  function newNode(id, name) {
    const node = document.createElementNS(svgNS, 'g');
    node.setAttribute('class', 'lens-area');
    node.dataset.locationId = id;
    node.dataset.name = name;
    const body = document.createElementNS(svgNS, 'polygon');
    body.setAttribute('class', 'lens-area-body');
    node.appendChild(body);
    // Built as a node with its name as text: a location name is free text somebody types.
    const label = document.createElementNS(svgNS, 'text');
    label.setAttribute('class', 'lens-area-label');
    label.setAttribute('dominant-baseline', 'middle');
    label.setAttribute('text-anchor', 'middle');
    label.textContent = name;
    node.appendChild(label);
    nodes.set(id, node);
    return node;
  }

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

  removeButton.addEventListener('click', function () {
    if (!selected || removeButton.disabled || !editor.editable()) return;
    const node = selected;
    const id = node.dataset.locationId;
    editor.checkpoint();
    record(id, EDIT.REMOVE);
    list.prepend(items.get(id) || panelItem(id, node.dataset.name));
    node.remove();
    select(null);
  });

  /* ----------------------------------------------------------------------
   * Moving and reshaping
   * ------------------------------------------------------------------- */

  function press(event) {
    if (event.button !== 0 || !editor.editable()) return false;
    const handle = event.target.closest('.lens-area-handle');
    const node = handle ? selected : event.target.closest('.lens-area');
    if (!node) {
      select(null);
      return false;
    }
    event.preventDefault();
    if (node !== selected) select(node);
    const point = editor.toRoom(event);
    drag = {
      node: node,
      corner: handle ? Number(handle.dataset.corner) : null,
      from: point,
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
    let corners;
    if (drag.corner !== null) {
      corners = drag.corners.map((corner) => corner.slice());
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

  function endDrag(event) {
    if (!drag) return;
    if (drag.moved) record(drag.node.dataset.locationId, EDIT.MOVE);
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
    // The press captured the pointer, so the browser sends the double click to the plan itself;
    // what lies under the pointer is asked of the document instead.
    const under = document.elementFromPoint(event.clientX, event.clientY);
    const handle = under && under.closest('.lens-area-handle');
    if (handle) {
      if (corners.length <= 3) return;
      editor.checkpoint();
      corners.splice(Number(handle.dataset.corner), 1);
    } else if (under && under.closest('.lens-area') === selected) {
      const point = editor.toRoom(event);
      editor.checkpoint();
      corners.splice(nearestEdge(corners, point) + 1, 0, [clampX(point.x), clampY(point.y)]);
    } else {
      return;
    }
    setCorners(selected, corners);
    record(selected.dataset.locationId, EDIT.MOVE);
    editor.refreshControls();
  });

  /* The index of the corner that starts the edge nearest the point. */
  function nearestEdge(corners, point) {
    let best = 0;
    let bestDistance = Infinity;
    corners.forEach(function (a, index) {
      const b = corners[(index + 1) % corners.length];
      const length = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 || 1;
      const t = Math.max(0, Math.min(1, ((point.x - a[0]) * (b[0] - a[0]) + (point.y - a[1]) * (b[1] - a[1])) / length));
      const distance = Math.hypot(point.x - (a[0] + t * (b[0] - a[0])), point.y - (a[1] + t * (b[1] - a[1])));
      if (distance < bestDistance) {
        bestDistance = distance;
        best = index;
      }
    });
    return best;
  }

  /* ----------------------------------------------------------------------
   * Saving
   * ------------------------------------------------------------------- */

  function cornersForSave(node) {
    return cornersOf(node).map(([x, y]) => [round(x), round(y)]);
  }

  async function save(failures) {
    for (const [id, intent] of Array.from(pending)) {
      const node = nodes.get(id);
      const name = node ? node.dataset.name : id;
      try {
        if (intent === INTENT.CREATE) {
          const created = await editor.request('POST', config.placementsUrl, {
            floor: config.floorId,
            location: Number(id),
            points: cornersForSave(node),
          });
          ids.set(id, String(created.id));
        } else if (intent === INTENT.UPDATE) {
          if (!ids.has(id)) throw new Error('placement no longer exists');
          await editor.request('PATCH', `${config.placementsUrl}${ids.get(id)}/`, { points: cornersForSave(node) });
        } else if (intent === INTENT.DELETE && ids.has(id)) {
          await editor.request('DELETE', `${config.placementsUrl}${ids.get(id)}/`);
          ids.delete(id);
        }
        record(id, EDIT.SAVED);
      } catch (error) {
        failures.push(`location ${name}: ${error.message}`);
      }
    }
  }

  /* ----------------------------------------------------------------------
   * What the editor asks of a part
   * ------------------------------------------------------------------- */

  editor.addPart({
    snapshot: function () {
      const state = new Map();
      nodes.forEach((node, id) => state.set(id, node.isConnected ? cornersOf(node) : null));
      return { areas: state, pending: new Map(pending) };
    },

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
      event.preventDefault();
      putDown(event);
      return true;
    },

    leave: function () {
      placing = null;
      list.querySelectorAll('.is-selected').forEach((item) => item.classList.remove('is-selected'));
    },

    press: press,
    deselect: () => selected && select(null),
    prompt: () => (placing ? `Click the plan to place ${placing.name}` : ''),

    position: function () {
      if (!selected) return '';
      return `${selected.dataset.name} · ${cornersOf(selected).length} corners`;
    },

    save: save,
  });

  document.addEventListener('keydown', function (event) {
    const typing = event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]');
    if (typing || !selected || !editor.editable()) return;
    if ((event.key === 'Delete' || event.key === 'Backspace') && !removeButton.disabled) {
      event.preventDefault();
      removeButton.click();
    }
  });
})();
