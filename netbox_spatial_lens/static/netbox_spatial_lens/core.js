/*
 * What the scripts of every page share: the names of the events they talk through, escaping text
 * for markup, reading the config a page hands them, finding what its template always holds and
 * reading its data attributes, a canvas as a PNG, wording a failure, following a click as a link would, and
 * what the browser and NetBox say of the theme, the motion and WebGL.
 */

// What a legend and a finder tell the rest of the page; `types/globals.d.ts` gives their details.
export const EVENTS = Object.freeze({ FILTER: 'lens:filter', FINDER: 'lens:finder' });

/** @type {Readonly<Record<string, string>>} */
const ENTITIES = Object.freeze({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' });

/**
 * Text made safe to put in markup, inside an element or a quoted attribute alike.
 * @param {unknown} value
 * @returns {string}
 */
export function escapeHtml(value) {
  return value == null ? '' : String(value).replace(/[&<>"']/g, (character) => ENTITIES[character]);
}

/**
 * What a failure says, for a status line or the console: a script can throw anything, not only an Error.
 * @param {unknown} error
 * @returns {string}
 */
export function errorText(error) {
  return error instanceof Error ? error.message : String(error);
}

/**
 * The reasons the REST API gave for refusing a request, in one line: NetBox answers with the messages for each field,
 * or with a detail.
 * @param {unknown} body The parsed body of the refusal.
 * @returns {string}
 */
export function refusalText(body) {
  if (Array.isArray(body)) return body.map(refusalText).filter(Boolean).join(' ');
  if (body && typeof body === 'object') return refusalText(Object.values(body));
  return typeof body === 'string' ? body : '';
}

/**
 * The element a page's template always holds at `selector`: a missing one is a template that no longer matches its
 * script, which this names rather than failing later on a null.
 * @template {Element} [T=HTMLElement]
 * @param {ParentNode} root
 * @param {string} selector
 * @returns {T}
 */
export function requiredElement(root, selector) {
  const element = root.querySelector(selector);
  if (!element) throw new Error(`netbox-spatial-lens: this page has no ${selector}`);
  return /** @type {T} */ (element);
}

/**
 * A data attribute the template always writes on `element`, by its `dataset` name.
 * @param {{ dataset: DOMStringMap }} element
 * @param {string} name
 * @returns {string}
 */
export function requiredData(element, name) {
  const value = element.dataset[name];
  if (value === undefined) throw new Error(`netbox-spatial-lens: an element has no data-${kebab(name)}`);
  return value;
}

/**
 * A number the template always writes in a data attribute of `element`.
 * @param {{ dataset: DOMStringMap }} element
 * @param {string} name
 * @returns {number}
 */
export function requiredNumber(element, name) {
  const value = Number.parseFloat(requiredData(element, name));
  if (Number.isNaN(value)) throw new Error(`netbox-spatial-lens: data-${kebab(name)} is not a number`);
  return value;
}

/** @param {string} name */
const kebab = (name) => name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);

/**
 * A canvas as a PNG. The browser gives null rather than an error for a canvas too large to encode.
 * @param {Pick<HTMLCanvasElement, 'toBlob'>} canvas
 * @returns {Promise<Blob>}
 */
export function pngOf(canvas) {
  return new Promise(function (resolve, reject) {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error('the browser could not encode the PNG'))),
      'image/png'
    );
  });
}

/**
 * The JSON a page hands its scripts in `<script id="…">`, or null on a page without it.
 * @param {string} id
 * @returns {any}
 */
export function readConfig(id) {
  const node = document.getElementById(id);
  return node ? JSON.parse(node.textContent || 'null') : null;
}

/* Go to a URL the way a link would: in a new tab for a middle click or with Ctrl or Cmd held,
   since a drawing on a canvas has no link for the browser to do that itself. */
/**
 * @param {string | null | undefined} url
 * @param {Pick<MouseEvent, 'button' | 'ctrlKey' | 'metaKey'>} [event]
 */
export function follow(url, event) {
  if (!url) return;
  if (event && (event.button === 1 || event.ctrlKey || event.metaKey)) window.open(url, '_blank', 'noopener');
  else window.location.href = url;
}

/**
 * Whether NetBox shows its dark theme, which it marks on the root element.
 * @returns {boolean}
 */
export function isDark() {
  return document.documentElement.getAttribute('data-bs-theme') === 'dark';
}

/** @returns {boolean} */
export function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/**
 * Whether this browser can draw in WebGL at all, asked before anything is downloaded.
 * @returns {boolean}
 */
export function hasWebGL() {
  try {
    const canvas = document.createElement('canvas');
    return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl'));
  } catch {
    return false;
  }
}
