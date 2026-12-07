/*
 * Picking bands out of a legend.
 *
 * The same behaviour on all three levels, so it is written once. A legend declares the group of
 * things it colours with `data-lens-filter`; anything on the page carrying
 * `data-lens-filterable="<that group>"` and a `data-band` joins in. Nothing here knows what a
 * rack, a device or a site is.
 *
 * A legend row is a toggle, like a tick in a finder: click a band to add it to the picked set,
 * click it again to take it out. Nothing picked means everything shows. So "the racks at 75% and
 * over" is two clicks, on the two top bands.
 *
 * A band is a key the server hands out, not a colour: two roles can wear one colour, and matched
 * on the colour they were picked together.
 *
 * It uses its own class, `is-filtered`, and never touches `is-dimmed`. Two of these pages
 * already have a selection model of their own that owns `is-dimmed` and clears it wholesale on
 * every click; sharing the class would have made picking a band and selecting a device cancel
 * each other out at random. Kept apart, they compose: pick the bands of racks that are nearly
 * full, then click one of them to trace it.
 *
 * A renderer that is not the DOM, such as the map's own layers on its canvas, cannot be reached
 * by a class. Those listen for the `lens:filter` event instead, which carries the same decision.
 *
 * The picked bands are kept in the URL hash (see `state.js`), so a reload or a shared link keeps
 * them.
 */
import { EVENTS } from 'lens/core';

// The class on what a band left unpicked recedes; this module is its only writer, and others import it to read it.
export const FILTERED = 'is-filtered';

/**
 * @typedef {object} Legends
 * @property {(group: string) => string[]} bands The bands picked in `group`.
 * @property {() => void} restore Picks the bands the view state carries; called once the page listens.
 */

/** @type {Legends} */
const NO_LEGENDS = Object.freeze({ bands: () => /** @type {string[]} */ ([]), restore() {} });

/**
 * @param {import('lens/state').ViewState | null} state
 * @returns {Legends}
 */
export function setupLegends(state) {
  const legends = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-lens-filter]'));
  if (!legends.length) return NO_LEGENDS;

  // group -> Map of band -> { label, count }. Empty means all of them, never none.
  /** @type {Map<string, Map<string, { label: string, count: number }>>} */
  const picked = new Map();

  /** @param {string} group */
  function buttonsOf(group) {
    return /** @type {NodeListOf<HTMLButtonElement>} */ (
      document.querySelectorAll(`[data-lens-filter="${group}"] [data-lens-band]`)
    );
  }

  /** @param {Element} button */
  function describe(button) {
    return {
      label: (button.querySelector('.lens-legend__label') || button).textContent.trim(),
      count: Number(button.querySelector('.lens-legend__count')?.textContent) || 0,
    };
  }

  /** @param {string} group */
  function apply(group) {
    const bands = picked.get(group);
    if (!bands) return;

    // `~=`: an element can belong to several groups, such as a rack in the legend's `racks` and
    // in the Tags finder's `rack-tags`.
    document.querySelectorAll(`[data-lens-filterable~="${group}"]`).forEach(function (node) {
      node.classList.toggle(FILTERED, bands.size > 0 && !bands.has(node.dataset.band ?? ''));
    });

    buttonsOf(group).forEach(function (button) {
      const on = bands.has(button.dataset.lensBand ?? '');
      button.classList.toggle('is-picked', on);
      button.setAttribute('aria-pressed', String(on));
    });

    // Marks the page while a group is narrowed, so a stylesheet can say so without the script
    // knowing which element carries the message.
    document.body.classList.toggle(`lens-filtering-${group}`, bands.size > 0);

    state?.set(`band-${group}`, [...bands.keys()]);

    // The labels and the tally come from the legend rather than from counting what is lit: one
    // site is both a marker on the map and a row in the list beside it, so the elements wearing
    // a band are not the things the reader is counting.
    const picks = [...bands.values()];
    document.dispatchEvent(
      new CustomEvent(EVENTS.FILTER, {
        detail: {
          group: group,
          bands: [...bands.keys()],
          label: picks.map((pick) => pick.label).join(', '),
          count: picks.reduce((total, pick) => total + pick.count, 0),
        },
      })
    );
  }

  legends.forEach(function (legend) {
    const group = legend.dataset.lensFilter;
    if (!group) return;
    /** @type {Map<string, { label: string, count: number }>} */
    const bands = new Map();
    picked.set(group, bands);
    legend.addEventListener('click', function (event) {
      const button = /** @type {HTMLButtonElement | null} */ (
        /** @type {Element} */ (event.target).closest('[data-lens-band]')
      );
      if (!button || button.disabled) return;
      const band = button.dataset.lensBand ?? '';
      if (bands.has(band)) bands.delete(band);
      else bands.set(band, describe(button));
      apply(group);
    });
  });

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    picked.forEach(function (bands, group) {
      if (!bands.size) return;
      bands.clear();
      apply(group);
    });
  });

  /* Bands carried in the URL. The page calls this once its own handlers for `lens:filter` are in
   * place, so a restored band reaches them like a clicked one. */
  function restore() {
    if (!state) return;
    picked.forEach(function (bands, group) {
      const wanted = new Set(state.get(`band-${group}`));
      if (!wanted.size) return;
      buttonsOf(group).forEach(function (button) {
        const band = button.dataset.lensBand;
        if (band !== undefined && !button.disabled && wanted.has(band)) bands.set(band, describe(button));
      });
      apply(group);
    });
  }

  return {
    bands: (group) => [...(picked.get(group) || new Map()).keys()],
    restore,
  };
}
