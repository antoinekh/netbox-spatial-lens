/*
 * The background layers in the layout editor: show, order, fade and calibrate them.
 *
 * A layer is the <image> the server drew, and its numbers live on its data attributes, as a
 * rack's do. Calibrating one makes it the thing the pointer moves: drag it, pull a corner to
 * resize it, or click two points a known distance apart to set its scale. Changes join the
 * editor's own undo, redo and Save, and are written through the REST API.
 *
 * Set up by the editor, which it registers with.
 */

import { errorText, requiredData, requiredElement, requiredNumber } from 'lens/core';
import { fromScreen } from 'lens/zoom';

/** @typedef {{ x: number, y: number }} Point */
/** @typedef {{ layers: Map<string, Record<string, string>>, dirty: Set<string> }} LayersSnapshot */

/**
 * @param {HTMLElement} panel
 * @param {import('lens/layout_editor').LayoutEditor} editor
 */
export function setupLayers(panel, editor) {
  const svg = editor.svg;
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const FIELDS = ['x', 'y', 'width', 'height', 'rotation', 'opacity', 'weight', 'enabled'];
  // The smallest side a layer can be pulled to, in centimetres.
  const SMALLEST = 10;
  // Presses closer together than this, in milliseconds, are one step to undo.
  const RUN = 800;
  const unitCm = requiredNumber(panel, 'unitCm');

  /** @type {Map<string, SVGImageElement>} */
  const images = new Map();
  svg
    .querySelectorAll('.lens-layers image[data-layer-id]')
    .forEach((image) => images.set(requiredData(image, 'layerId'), /** @type {SVGImageElement} */ (image)));
  /** @type {Map<string, HTMLElement>} */
  const rows = new Map();
  panel
    .querySelectorAll('[data-lens-layer]')
    .forEach((row) => rows.set(requiredData(row, 'lensLayer'), /** @type {HTMLElement} */ (row)));

  // The template writes a layer's image and its row from one list, so an id names both.
  /** @param {string} id */
  function imageOf(id) {
    const image = images.get(id);
    if (!image) throw new Error(`netbox-spatial-lens: no layer ${id} on the plan`);
    return image;
  }
  /** @param {string} id */
  function rowOf(id) {
    const row = rows.get(id);
    if (!row) throw new Error(`netbox-spatial-lens: no layer ${id} in the panel`);
    return row;
  }
  /** @param {Element} row */
  const imageOfRow = (row) => imageOf(requiredData(row, 'lensLayer'));

  /** @type {Set<string>} */
  const dirty = new Set();
  // Width over height of each image file, once it is known.
  /** @type {Map<string, number>} */
  const ratios = new Map();
  // The layer being calibrated, while the editor is in its calibrating mode.
  /** @type {SVGImageElement | null} */
  let calibrating = null;
  // A corner pulled about the `anchor` opposite it, or the whole layer moved by its offset from the pointer.
  /** @type {{ anchor: Point, sx: number, sy: number, moved: boolean } | { offsetX: number, offsetY: number, moved: boolean } | null} */
  let drag = null;
  // Setting a scale: click two points a known distance apart, then type the distance.
  const SCALE = Object.freeze({ OFF: 'off', FIRST: 'first', SECOND: 'second', DISTANCE: 'distance' });
  const SCALE_PROMPT = Object.freeze({
    [SCALE.OFF]: '',
    [SCALE.FIRST]: 'Click the first of two points a known distance apart',
    [SCALE.SECOND]: 'Click the second point',
    [SCALE.DISTANCE]: '',
  });
  /** @type {typeof SCALE[keyof typeof SCALE]} */
  let scaleStep = SCALE.OFF;
  /** @type {Point[]} */
  let scalePoints = [];
  /** @type {{ key: string | null, at: number }} */
  let lastRun = { key: null, at: 0 };

  /**
   * @param {number} value
   * @param {number} places
   */
  const round = (value, places) => Math.round(value * 10 ** places) / 10 ** places;

  /**
   * @param {Element} image
   * @returns {Point}
   */
  function centre(image) {
    return {
      x: requiredNumber(image, 'x') + requiredNumber(image, 'width') / 2,
      y: requiredNumber(image, 'y') + requiredNumber(image, 'height') / 2,
    };
  }

  /* Turn a vector by the rotation of a layer, or back with `sign` -1. */
  /**
   * @param {Point} vector
   * @param {number} degrees
   * @param {1 | -1} sign
   * @returns {Point}
   */
  function turn(vector, degrees, sign) {
    const angle = (sign * degrees * Math.PI) / 180;
    return {
      x: vector.x * Math.cos(angle) - vector.y * Math.sin(angle),
      y: vector.x * Math.sin(angle) + vector.y * Math.cos(angle),
    };
  }

  /* ----------------------------------------------------------------------
   * Drawing a layer from its data, and the frame round the one being calibrated
   * ------------------------------------------------------------------- */

  const frame = document.createElementNS(SVG_NS, 'g');
  frame.setAttribute('class', 'lens-calibration');
  const outline = document.createElementNS(SVG_NS, 'rect');
  outline.setAttribute('class', 'lens-calibration__outline');
  frame.appendChild(outline);
  const handles = [
    [-1, -1],
    [1, -1],
    [1, 1],
    [-1, 1],
  ].map(function ([sx, sy]) {
    const handle = document.createElementNS(SVG_NS, 'circle');
    handle.setAttribute('class', 'lens-calibration__handle');
    handle.dataset.sx = String(sx);
    handle.dataset.sy = String(sy);
    frame.appendChild(handle);
    return handle;
  });
  const measure = document.createElementNS(SVG_NS, 'g');
  measure.setAttribute('class', 'lens-calibration__measure');

  /** @param {SVGImageElement} image */
  function apply(image) {
    const data = image.dataset;
    ['x', 'y', 'width', 'height', 'opacity'].forEach((field) => image.setAttribute(field, requiredData(image, field)));
    const at = centre(image);
    const rotation = requiredNumber(image, 'rotation');
    const transform = rotation ? `rotate(${rotation} ${at.x} ${at.y})` : '';
    if (transform) image.setAttribute('transform', transform);
    else image.removeAttribute('transform');
    if (data.enabled === 'true') image.removeAttribute('display');
    else image.setAttribute('display', 'none');

    const id = requiredData(image, 'layerId');
    const row = rowOf(id);
    row.classList.toggle('is-dirty', dirty.has(id));
    inputOf(row, '[data-lens-layer-enabled]').checked = data.enabled === 'true';
    inputOf(row, '[data-lens-layer-opacity]').value = requiredData(image, 'opacity');
    const rotationInput = inputOf(row, '[data-lens-layer-rotation]');
    if (document.activeElement !== rotationInput) rotationInput.value = String(round(rotation, 1));
    if (image === calibrating) drawFrame();
  }

  /* The frame is sized in room centimetres, so its lines and handles are scaled to stay the same
     size on screen at any zoom. */
  /**
   * @param {Element} row
   * @param {string} selector
   */
  function inputOf(row, selector) {
    return /** @type {HTMLInputElement} */ (requiredElement(row, selector));
  }

  function drawFrame() {
    if (!calibrating) return frame.remove();
    // The plan is scaled and moved, never turned, so one entry of the matrix is its scale.
    const perPixel = fromScreen(svg).a;
    const width = requiredNumber(calibrating, 'width');
    const height = requiredNumber(calibrating, 'height');
    const at = centre(calibrating);
    frame.setAttribute('transform', `translate(${at.x} ${at.y}) rotate(${requiredNumber(calibrating, 'rotation')})`);
    outline.setAttribute('x', String(-width / 2));
    outline.setAttribute('y', String(-height / 2));
    outline.setAttribute('width', String(width));
    outline.setAttribute('height', String(height));
    outline.style.strokeWidth = String(1.5 * perPixel);
    handles.forEach(function (handle) {
      handle.setAttribute('cx', String((Number(handle.dataset.sx) * width) / 2));
      handle.setAttribute('cy', String((Number(handle.dataset.sy) * height) / 2));
      handle.setAttribute('r', String(6 * perPixel));
      handle.style.strokeWidth = String(1.5 * perPixel);
    });

    measure.replaceChildren();
    scalePoints.forEach(function (point) {
      const dot = document.createElementNS(SVG_NS, 'circle');
      dot.setAttribute('cx', String(point.x));
      dot.setAttribute('cy', String(point.y));
      dot.setAttribute('r', String(4 * perPixel));
      measure.appendChild(dot);
    });
    if (scalePoints.length === 2) {
      const line = document.createElementNS(SVG_NS, 'line');
      line.setAttribute('x1', String(scalePoints[0].x));
      line.setAttribute('y1', String(scalePoints[0].y));
      line.setAttribute('x2', String(scalePoints[1].x));
      line.setAttribute('y2', String(scalePoints[1].y));
      line.style.strokeWidth = String(2 * perPixel);
      measure.appendChild(line);
    }
    if (!frame.isConnected) svg.append(frame, measure);
  }

  new MutationObserver(drawFrame).observe(svg, { attributes: true, attributeFilter: ['viewBox'] });

  /* ----------------------------------------------------------------------
   * Changing a layer
   * ------------------------------------------------------------------- */

  /* Called before a change. `run` names a change made in small steps, such as a slider being
     pulled or an arrow key held, so the whole run is one step to undo. */
  /** @param {string} [run] */
  function begin(run) {
    const now = Date.now();
    if (!run || lastRun.key !== run || now - lastRun.at > RUN) editor.checkpoint();
    lastRun = { key: run || null, at: now };
  }

  /** @param {SVGImageElement} image */
  function changed(image) {
    dirty.add(requiredData(image, 'layerId'));
    apply(image);
    editor.refreshControls();
  }

  /* Resize about `anchor`, a room point that stays where it is, to `width` at the image's own
     proportions. `offset` is where the centre sits from the anchor, in the layer's own axes and
     in units of the new size. */
  /**
   * @param {SVGImageElement} image
   * @param {Point} anchor
   * @param {number} width
   * @param {Point} offset
   */
  function resize(image, anchor, width, offset) {
    const ratio =
      ratios.get(requiredData(image, 'layerId')) || requiredNumber(image, 'width') / requiredNumber(image, 'height');
    const height = width / ratio;
    const toCentre = turn({ x: offset.x * width, y: offset.y * height }, requiredNumber(image, 'rotation'), 1);
    image.dataset.width = String(round(width, 1));
    image.dataset.height = String(round(height, 1));
    image.dataset.x = String(round(anchor.x + toCentre.x - width / 2, 1));
    image.dataset.y = String(round(anchor.y + toCentre.y - height / 2, 1));
  }

  /* The proportions of the file itself: a layer created by typing a width and a height is
     seldom at them, and a drawing stretched one way cannot be put to scale. */
  /** @param {SVGImageElement} image */
  function loadRatio(image) {
    const id = requiredData(image, 'layerId');
    if (ratios.has(id)) return;
    const probe = new Image();
    probe.onload = function () {
      if (probe.naturalWidth && probe.naturalHeight) ratios.set(id, probe.naturalWidth / probe.naturalHeight);
    };
    probe.src = /** @type {string} */ (image.getAttribute('href'));
  }

  /* ----------------------------------------------------------------------
   * Calibration
   * ------------------------------------------------------------------- */

  /* Ask the editor for its calibrating mode, or to leave it; the editor calls `show(null)` back
     through the part's `leave()`. */
  /** @param {SVGImageElement | null} image */
  function calibrate(image) {
    if (!image) return editor.setMode(editor.MODE.IDLE);
    editor.setMode(editor.MODE.CALIBRATING);
    show(image);
  }

  /** @param {SVGImageElement | null} image */
  function show(image) {
    setScaleStep(SCALE.OFF);
    calibrating = image;
    svg.classList.toggle('lens-floor--calibrating', Boolean(image));
    images.forEach((other) => other.classList.toggle('is-calibrating', other === image));
    const shownId = image ? requiredData(image, 'layerId') : null;
    rows.forEach(function (row, id) {
      const on = id === shownId;
      row.classList.toggle('is-calibrating', on);
      requiredElement(row, '[data-lens-layer-tools]').hidden = !on;
      requiredElement(row, '[data-lens-layer-scale-form]').hidden = true;
      const button = requiredElement(row, '[data-lens-layer-calibrate]');
      button.classList.toggle('active', on);
      button.setAttribute('aria-pressed', String(on));
    });
    if (image) loadRatio(image);
    drawFrame();
    editor.refreshControls();
  }

  function scaleForm() {
    const row = rowOf(requiredData(/** @type {SVGImageElement} */ (calibrating), 'layerId'));
    return /** @type {HTMLFormElement} */ (requiredElement(row, '[data-lens-layer-scale-form]'));
  }

  /* The only writer of `scaleStep`. */
  /** @param {typeof SCALE[keyof typeof SCALE]} next */
  function setScaleStep(next) {
    scaleStep = next;
    if (next === SCALE.OFF || next === SCALE.FIRST) scalePoints = [];
    if (calibrating) {
      const form = scaleForm();
      form.hidden = next !== SCALE.DISTANCE;
      if (next === SCALE.DISTANCE) /** @type {HTMLInputElement} */ (form.querySelector('input')).focus();
    }
    drawFrame();
    editor.refreshControls();
  }

  /** @param {Point} point */
  function addScalePoint(point) {
    scalePoints.push({ x: point.x, y: point.y });
    setScaleStep(scalePoints.length === 1 ? SCALE.SECOND : SCALE.DISTANCE);
  }

  /** @param {number} distance */
  function applyScale(distance) {
    if (scaleStep !== SCALE.DISTANCE) return;
    const [first, second] = scalePoints;
    const drawn = Math.hypot(second.x - first.x, second.y - first.y);
    if (!(distance > 0) || !drawn) return;
    const factor = (distance * unitCm) / drawn;
    const image = /** @type {SVGImageElement} */ (calibrating);
    begin();
    // The first point stays where it is on the room, and the drawing grows or shrinks about it.
    const at = centre(image);
    const width = requiredNumber(image, 'width') * factor;
    const ratio = ratios.get(requiredData(image, 'layerId'));
    const height = ratio ? width / ratio : requiredNumber(image, 'height') * factor;
    image.dataset.width = String(round(width, 1));
    image.dataset.height = String(round(height, 1));
    image.dataset.x = String(round(first.x + (at.x - first.x) * factor - width / 2, 1));
    image.dataset.y = String(round(first.y + (at.y - first.y) * factor - height / 2, 1));
    setScaleStep(SCALE.OFF);
    changed(image);
  }

  /* ----------------------------------------------------------------------
   * The pointer and the keyboard, while a layer is calibrated
   * ------------------------------------------------------------------- */

  /** @param {PointerEvent} event */
  function claims(event) {
    if (!calibrating || event.button !== 0) return false;
    const point = editor.toRoom(event);
    if (scaleStep === SCALE.FIRST || scaleStep === SCALE.SECOND) {
      event.preventDefault();
      addScalePoint(point);
      return true;
    }
    const handle = /** @type {Element} */ (event.target).closest('.lens-calibration__handle');
    if (!handle && event.target !== calibrating) return true;
    event.preventDefault();
    const at = centre(calibrating);
    if (handle) {
      // The corner opposite the one being pulled is the one that stays put.
      const sx = Number(handle.dataset.sx);
      const sy = Number(handle.dataset.sy);
      const corner = turn(
        { x: (-sx * requiredNumber(calibrating, 'width')) / 2, y: (-sy * requiredNumber(calibrating, 'height')) / 2 },
        requiredNumber(calibrating, 'rotation'),
        1
      );
      drag = { anchor: { x: at.x + corner.x, y: at.y + corner.y }, sx: sx, sy: sy, moved: false };
    } else {
      drag = {
        offsetX: point.x - requiredNumber(calibrating, 'x'),
        offsetY: point.y - requiredNumber(calibrating, 'y'),
        moved: false,
      };
    }
    svg.setPointerCapture(event.pointerId);
    return true;
  }

  svg.addEventListener('pointermove', function (event) {
    if (!drag || !calibrating) return;
    const point = editor.toRoom(event);
    if (!drag.moved) begin();
    drag.moved = true;
    if ('anchor' in drag) {
      const pulled = turn(
        { x: point.x - drag.anchor.x, y: point.y - drag.anchor.y },
        requiredNumber(calibrating, 'rotation'),
        -1
      );
      const ratio = requiredNumber(calibrating, 'width') / requiredNumber(calibrating, 'height');
      const width = Math.max(Math.abs(pulled.x), Math.abs(pulled.y) * ratio, SMALLEST);
      resize(calibrating, drag.anchor, width, { x: drag.sx / 2, y: drag.sy / 2 });
    } else {
      calibrating.dataset.x = String(round(point.x - drag.offsetX, 1));
      calibrating.dataset.y = String(round(point.y - drag.offsetY, 1));
    }
    dirty.add(requiredData(calibrating, 'layerId'));
    apply(calibrating);
    editor.showPosition();
  });

  /** @param {PointerEvent} event */
  function endDrag(event) {
    if (!drag) return;
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
    const moved = drag.moved;
    drag = null;
    if (moved) editor.refreshControls();
  }

  svg.addEventListener('pointerup', endDrag);
  svg.addEventListener('pointercancel', endDrag);

  /** @type {Record<string, [number, number]>} */
  const NUDGES = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

  document.addEventListener('keydown', function (event) {
    if (!calibrating) return;
    const typing =
      event.target instanceof Element && event.target.closest('input, textarea, select, [contenteditable]');
    if (event.key === 'Escape') {
      if (scaleStep !== SCALE.OFF) return setScaleStep(SCALE.OFF);
      return calibrate(null);
    }
    const direction = NUDGES[event.key];
    if (!direction || typing || event.ctrlKey || event.metaKey || !editor.editable()) return;
    event.preventDefault();
    begin(`nudge-${calibrating.dataset.layerId}`);
    const step = event.shiftKey ? 1 : editor.grid || 10;
    calibrating.dataset.x = String(round(requiredNumber(calibrating, 'x') + direction[0] * step, 1));
    calibrating.dataset.y = String(round(requiredNumber(calibrating, 'y') + direction[1] * step, 1));
    changed(calibrating);
  });

  /* ----------------------------------------------------------------------
   * The panel
   * ------------------------------------------------------------------- */

  /* The rows in the order the layers are drawn, and the weights that keep them in it. */
  /**
   * @param {Element} row
   * @param {number} by
   */
  function reorder(row, by) {
    const order = Array.from(panel.querySelectorAll('[data-lens-layer]'));
    const from = order.indexOf(row);
    const to = from + by;
    if (to < 0 || to >= order.length) return;
    begin();
    order.splice(to, 0, order.splice(from, 1)[0]);
    order.forEach(function (item, index) {
      const image = imageOfRow(item);
      const weight = String((index + 1) * 10);
      if (image.dataset.weight !== weight) {
        image.dataset.weight = weight;
        dirty.add(requiredData(image, 'layerId'));
      }
    });
    placeInOrder();
    editor.refreshControls();
  }

  function placeInOrder() {
    /**
     * @param {string} a
     * @param {string} b
     */
    const byWeight = (a, b) => requiredNumber(imageOf(a), 'weight') - requiredNumber(imageOf(b), 'weight');
    const ids = Array.from(images.keys()).sort(byWeight);
    const list = requiredElement(panel, '[data-lens-layer-list]');
    ids.forEach(function (id) {
      list.appendChild(rowOf(id));
      const image = imageOf(id);
      /** @type {ParentNode} */ (image.parentNode).appendChild(image);
      apply(image);
    });
  }

  panel.addEventListener('click', function (event) {
    const target = /** @type {Element} */ (event.target);
    const row = target.closest('[data-lens-layer]');
    if (!row || !editor.editable()) return;
    const image = imageOfRow(row);
    if (target.closest('[data-lens-layer-calibrate]')) return calibrate(image === calibrating ? null : image);
    if (target.closest('[data-lens-layer-up]')) return reorder(row, -1);
    if (target.closest('[data-lens-layer-down]')) return reorder(row, 1);
    if (target.closest('[data-lens-layer-scale]')) return setScaleStep(SCALE.FIRST);
  });

  panel.addEventListener('input', function (event) {
    const control = /** @type {HTMLInputElement} */ (event.target);
    const row = control.closest('[data-lens-layer]');
    if (!row) return;
    const image = imageOfRow(row);
    // While the layout is written, the control goes back to the value the layer holds.
    if (!editor.editable()) return apply(image);
    if (control.matches('[data-lens-layer-enabled]')) {
      begin();
      image.dataset.enabled = String(control.checked);
    } else if (control.matches('[data-lens-layer-opacity]')) {
      begin(`opacity-${row.dataset.lensLayer}`);
      image.dataset.opacity = control.value;
    } else if (control.matches('[data-lens-layer-rotation]')) {
      const degrees = parseFloat(control.value);
      if (Number.isNaN(degrees)) return;
      begin(`rotation-${row.dataset.lensLayer}`);
      // Kept in [0, 360) because the model validates that range.
      image.dataset.rotation = String(round(((degrees % 360) + 360) % 360, 1) % 360);
    } else {
      return;
    }
    changed(image);
  });

  panel.addEventListener('submit', function (event) {
    const form = /** @type {Element} */ (event.target).closest('[data-lens-layer-scale-form]');
    if (!form) return;
    event.preventDefault();
    if (!editor.editable()) return;
    applyScale(parseFloat(/** @type {HTMLInputElement} */ (form.querySelector('input')).value));
  });

  /* ----------------------------------------------------------------------
   * What the editor asks of a part
   * ------------------------------------------------------------------- */

  editor.addPart({
    /** @returns {LayersSnapshot} */
    snapshot: function () {
      /** @type {LayersSnapshot['layers']} */
      const state = new Map();
      images.forEach(function (image, id) {
        state.set(id, Object.fromEntries(FIELDS.map((field) => [field, requiredData(image, field)])));
      });
      return { layers: state, dirty: new Set(dirty) };
    },

    /** @param {LayersSnapshot} state */
    restore: function (state) {
      dirty.clear();
      state.dirty.forEach((id) => dirty.add(id));
      state.layers.forEach((fields, id) => Object.assign(imageOf(id).dataset, fields));
      setScaleStep(SCALE.OFF);
      placeInOrder();
    },

    pending: () => dirty.size,
    claims: claims,
    leave: () => show(null),
    prompt: () => SCALE_PROMPT[scaleStep],

    position: function () {
      if (!calibrating) return '';
      const data = calibrating.dataset;
      return `${data.name} · x ${data.x} cm · y ${data.y} cm · ${data.width} × ${data.height} cm · ${data.rotation}°`;
    },

    save: async function (failures) {
      for (const id of Array.from(dirty)) {
        const image = imageOf(id);
        try {
          await editor.request('PATCH', requiredData(rowOf(id), 'url'), {
            x: requiredNumber(image, 'x'),
            y: requiredNumber(image, 'y'),
            width: requiredNumber(image, 'width'),
            height: requiredNumber(image, 'height'),
            rotation: requiredNumber(image, 'rotation'),
            opacity: requiredNumber(image, 'opacity'),
            weight: requiredNumber(image, 'weight'),
            enabled: image.dataset.enabled === 'true',
          });
          dirty.delete(id);
          rowOf(id).classList.remove('is-dirty');
        } catch (error) {
          failures.push(`layer ${image.dataset.name}: ${errorText(error)}`);
        }
      }
    },
  });

  // A link from the layer form asks for the layer just made, which is the newest one.
  if (new URLSearchParams(window.location.hash.slice(1)).get('calibrate') === 'latest' && images.size) {
    const newest = String(Math.max(...Array.from(images.keys()).map(Number)));
    calibrate(imageOf(newest));
  }
}
