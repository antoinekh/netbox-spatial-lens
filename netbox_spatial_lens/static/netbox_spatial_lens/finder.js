/*
 * Finding one thing among hundreds, and narrowing the drawing to a handful of them.
 *
 * The same behaviour wherever a list is too long to read: a button, a search box under it, and
 * rows you tick. Written once, the way `legend.js` is, and it knows nothing about sites,
 * circuits or cables.
 *
 * A finder declares the group it narrows with `data-lens-finder`, and which data attribute
 * carries identity on the things it narrows with `data-lens-finder-key`. Anything on the page
 * carrying `data-lens-filterable="<that group>"` and that attribute joins in, and recedes when
 * it is not among the picks. Empty means all of them, never none.
 *
 * It composes with the legends rather than competing with them: this owns `is-unfocused`, the
 * legend owns `is-filtered`, and a thing has to survive both to stay lit. Pages that draw
 * somewhere a class cannot reach, such as the map's own canvas layers, listen for
 * `lens:finder` instead, which carries the same decision.
 */
import { EVENTS, requiredElement } from 'lens/core';
import { FILTERED } from 'lens/legend';

// The class on what a finder leaves out; this module is its only writer, and others import it to read it.
export const UNFOCUSED = 'is-unfocused';

/**
 * @typedef {object} Finders
 * @property {(group: string) => Set<string>} picked The ids ticked in `group`.
 * @property {(group: string, id: string | number) => boolean} inFocus Whether `id` survives `group`'s ticks.
 * @property {() => void} restore Ticks the rows the view state carries; called once the page listens.
 */

/** @type {Finders} */
const NO_FINDERS = Object.freeze({ picked: () => new Set(), inFocus: () => true, restore() {} });

/**
 * @param {import('lens/state').ViewState | null} state
 * @returns {Finders}
 */
export function setupFinders(state) {
  const finders = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-lens-finder]'));
  if (!finders.length) return NO_FINDERS;

  // group -> Set of picked ids, as strings. Empty means "all of them", never "none".
  /** @type {Map<string, Set<string>>} */
  const picked = new Map();

  /* node -> the Set of finder groups that currently leave it out.
   *
   * A rack can be narrowed by several finders at once: by Tags and by a custom field. It is out
   * of focus while any one of them excludes it, so each finder records its own verdict here
   * rather than setting the shared class, which the next finder would overwrite. */
  /** @type {WeakMap<Element, Set<string>>} */
  const excludedBy = new WeakMap();

  /**
   * @param {Element} node
   * @param {string} group
   * @param {boolean} excluded
   */
  function setExcluded(node, group, excluded) {
    let groups = excludedBy.get(node);
    if (!groups) {
      groups = new Set();
      excludedBy.set(node, groups);
    }
    if (excluded) groups.add(group);
    else groups.delete(group);
    node.classList.toggle(UNFOCUSED, groups.size > 0);
  }

  /** @param {Element} finder */
  function rowsOf(finder) {
    return finder.querySelectorAll('[data-lens-pick]');
  }

  /** @param {string} group */
  function apply(group) {
    const finder = requiredElement(document, `[data-lens-finder="${group}"]`);
    const chosen = picked.get(group);
    if (!chosen) return;
    const key = finder.dataset.lensFinderKey;

    // An element can belong to several groups (`~=`), and can carry several ids separated by
    // spaces, as a rack carries its tags. It stays in focus if any of its ids is picked.
    document.querySelectorAll(`[data-lens-filterable~="${group}"]`).forEach(function (node) {
      const ids = String(node.dataset.lensPick || (key ? node.dataset[key] : '') || '')
        .split(/\s+/)
        .filter(Boolean);
      setExcluded(node, group, Boolean(chosen.size) && !ids.some((id) => chosen.has(id)));
    });

    rowsOf(finder).forEach(function (row) {
      row.setAttribute('aria-checked', String(chosen.has(row.dataset.lensPick ?? '')));
    });
    finder.classList.toggle('is-picking', Boolean(chosen.size));

    summarise(finder);
    requiredElement(finder, '[data-lens-finder-clear]').hidden = !chosen.size;

    state?.set(`pick-${group}`, [...chosen]);

    document.dispatchEvent(
      new CustomEvent(EVENTS.FINDER, {
        detail: { group: group, picked: [...chosen] },
      })
    );
  }

  /* What the button and the foot of the panel say: how many rows are ticked, or how many the
     legend has left to tick. */
  /** @param {Element} finder */
  function summarise(finder) {
    const chosen = picked.get(finder.dataset.lensFinder ?? '') ?? new Set();
    const rows = [...rowsOf(finder)];
    const total = rows.length;
    const offered = rows.filter((row) => !row.classList.contains(FILTERED)).length;
    // The button says how far the drawing is narrowed while its panel is shut: "2/28" once two
    // rows are ticked, and the plain total when none is.
    const count = finder.querySelector('[data-lens-finder-count]');
    if (count) {
      count.textContent = chosen.size ? `${chosen.size}/${total}` : String(total);
      count.classList.toggle('text-bg-primary', Boolean(chosen.size));
      count.classList.toggle('text-bg-secondary', !chosen.size);
    }
    const noun = finder.dataset.lensFinderNoun || 'row';
    const nouns = `${noun}${total === 1 ? '' : 's'}`;
    let summary = offered < total ? `${offered} of ${total} ${nouns}` : `${total} ${nouns}`;
    if (chosen.size) summary = `${chosen.size} of ${total} picked`;
    requiredElement(finder, '[data-lens-finder-summary]').textContent = summary;
  }

  // A legend band changes which rows are offered.
  document.addEventListener(EVENTS.FILTER, () => finders.forEach(summarise));

  /**
   * @param {Element} finder
   * @param {string} term
   */
  function filterRows(finder, term) {
    const needle = term.trim().toLowerCase();
    let shown = 0;
    rowsOf(finder).forEach(function (row) {
      const hit = !needle || (row.dataset.lensName || '').toLowerCase().includes(needle);
      row.classList.toggle('is-hidden', !hit);
      if (hit) shown += 1;
    });
    requiredElement(finder, '[data-lens-finder-empty]').hidden = shown > 0;
  }

  /** @param {Element | null} except */
  function closeFinders(except) {
    finders.forEach(function (finder) {
      if (finder === except) return;
      requiredElement(finder, '[data-lens-finder-panel]').hidden = true;
      requiredElement(finder, '[data-lens-finder-toggle]').setAttribute('aria-expanded', 'false');
    });
  }

  finders.forEach(function (finder) {
    const group = finder.dataset.lensFinder;
    if (!group) return;
    const toggle = requiredElement(finder, '[data-lens-finder-toggle]');
    const panel = requiredElement(finder, '[data-lens-finder-panel]');
    const search = /** @type {HTMLInputElement} */ (requiredElement(finder, '[data-lens-finder-search]'));
    /** @type {Set<string>} */
    const chosen = new Set();
    picked.set(group, chosen);

    toggle.addEventListener('click', function () {
      const open = panel.hidden;
      closeFinders(finder);
      panel.hidden = !open;
      toggle.setAttribute('aria-expanded', String(open));
      // A panel opened to find something should be ready to be typed into.
      if (open) search.focus();
      // Right-aligned if opening it left would run off the edge of the card.
      const box = panel.getBoundingClientRect();
      finder.classList.toggle('lens-finder--right', !open ? false : box.right > window.innerWidth - 8);
    });

    search.addEventListener('input', () => filterRows(finder, search.value));

    finder.addEventListener('click', function (event) {
      const target = /** @type {Element} */ (event.target);
      if (target.closest('.lens-cable__open')) return; // a real link; let it navigate
      const row = target.closest('[data-lens-pick]');
      if (!row) return;
      const id = row.dataset.lensPick;
      if (id === undefined) return;
      if (chosen.has(id)) chosen.delete(id);
      else chosen.add(id);
      apply(group);
    });

    finder.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      const row = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('[data-lens-pick]'));
      if (!row) return;
      event.preventDefault();
      row.click();
    });

    requiredElement(finder, '[data-lens-finder-clear]').addEventListener('click', function () {
      chosen.clear();
      apply(group);
    });
  });

  // Clicking away puts the lists back. They are a way to reach the drawing, not a place to stay.
  document.addEventListener('click', function (event) {
    if (!(/** @type {Element} */ (event.target).closest('[data-lens-finder]'))) closeFinders(null);
  });

  // Escape clears here as it does everywhere else in the lens: the lists close and every tick
  // goes, so the drawing is whole again.
  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    closeFinders(null);
    picked.forEach(function (chosen, group) {
      if (!chosen.size) return;
      chosen.clear();
      apply(group);
    });
  });

  /* Ticks carried in the URL, for the same reason and at the same moment the legend's bands are
   * (see `legend.js`). Only ids that are still rows are kept. */
  function restore() {
    if (!state) return;
    finders.forEach(function (finder) {
      const group = finder.dataset.lensFinder;
      if (!group) return;
      const rows = new Set([...rowsOf(finder)].map((row) => row.dataset.lensPick));
      const asked = state.get(`pick-${group}`);
      const chosen = picked.get(group);
      if (!chosen || !asked.length) return;
      asked.filter((id) => rows.has(id)).forEach((id) => chosen.add(id));
      // Even with no row left to tick, so the address stops asking for what this page does not offer.
      apply(group);
    });
  }

  return {
    picked: (group) => picked.get(group) || new Set(),
    inFocus: function (group, id) {
      const chosen = picked.get(group);
      return !chosen?.size || chosen.has(String(id));
    },
    restore,
  };
}
