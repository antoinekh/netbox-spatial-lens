/*
 * What the scripts of every page share: the names of the events they talk through, escaping text
 * for markup, reading the config a page hands them, and wording a failure.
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
 * The JSON a page hands its scripts in `<script id="…">`, or null on a page without it.
 * @param {string} id
 * @returns {any}
 */
export function readConfig(id) {
  const node = document.getElementById(id);
  return node ? JSON.parse(node.textContent) : null;
}
