/*
 * Floor plan: the switch between the 3D room and the 2D plan, hovering the plan, finding a rack
 * by name, and the rack table under both.
 *
 * Picking a legend band is not here. It is the same behaviour on all three levels and lives in
 * legend.js, driven by data attributes; this file only has to compose with it, which it does by
 * owning a different class. The band recedes a rack with `is-filtered`, the search with
 * `is-searched-out`, and a rack is on show when it carries neither. Neither has to know the
 * other exists. The table rows carry the same attributes as the racks, so both narrowings reach
 * them too, and there they hide the row rather than fade it.
 *
 * Everything the card can say is already in the markup. A rack carries its name, its colouring
 * reading and the facts behind it on its own data attributes, so hovering costs no request and
 * works the same whether the page was rendered a second ago or came back from the cache.
 *
 * The entry of the floor page: the end of this file sets up, in order, what the page shares with
 * the other levels, the plan, and the 3D room.
 */
import { EVENTS, readConfig } from 'lens/core';
import { setupExport } from 'lens/export';
import { setupFinders } from 'lens/finder';
import { startFloor3d } from 'lens/floor3d';
import { ANY_KIND, cardHtml, itemsIn } from 'lens/kinds';
import { setupLegends } from 'lens/legend';
import { startViewState } from 'lens/state';
import { makeZoomable } from 'lens/zoom';

/**
 * @typedef {object} FloorPlan
 * @property {() => string} searchTerm
 * @property {(handler: () => void) => void} onSearch
 * @property {(texts: string[]) => boolean} matchesSearch Whether one of `texts` holds the term in the find box.
 * @property {(reason: string) => void} unavailable The 3D room could not be drawn: the plan takes its place.
 */

/**
 * @param {import('lens/state').ViewState} state
 * @returns {FloorPlan | null}
 */
function setupFloorPlan(state) {
  const svg = /** @type {SVGSVGElement | null} */ (document.querySelector('.lens-floor'));
  if (!svg) return null;

  const plan = document.querySelector('[data-lens-plan]');
  const hover = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-hover]'));
  const find = /** @type {HTMLInputElement | null} */ (document.querySelector('[data-lens-find]'));
  // The box, not the input inside it: the stylesheet draws the warning on the bordered label.
  const findBox = find ? find.closest('.lens-find') : null;
  const table = /** @type {HTMLTableElement | null} */ (document.querySelector('[data-lens-rack-table]'));
  const rows = table ? Array.from(table.querySelectorAll('tbody tr')) : [];
  const rowCount = document.querySelector('[data-lens-rack-count]');
  // What the plan draws, and the table rows that stand for the same objects.
  const drawn = itemsIn(svg);
  const listed = table ? itemsIn(table) : [];
  const drawnByElement = new Map(drawn.map((entry) => [entry.element, entry]));
  const drawnByKey = new Map(drawn.filter((entry) => entry.key).map((entry) => [entry.key, entry]));
  /** @param {import('lens/kinds').PlanItem[]} entries */
  const findable = (entries) => entries.filter(({ kind, item }) => kind.findBy(item).length);
  // What joins other objects on the plan, such as a cable run between two racks.
  const joining = drawn.filter(({ kind, item }) => kind.ends(item).length);

  let term = '';
  /** @type {((term: string) => void)[]} */
  const searchHandlers = [];

  /* ----------------------------------------------------------------------
   * Finding a rack
   * ------------------------------------------------------------------- */

  /** @param {string[]} texts */
  function matches(texts) {
    return !term || texts.some((text) => text.toLowerCase().includes(term));
  }

  function applySearch() {
    svg.classList.toggle('lens-floor--filtering', Boolean(term));
    findable([...drawn, ...listed]).forEach(function ({ element, kind, item }) {
      element.classList.toggle('is-searched-out', !matches(kind.findBy(item)));
    });
    state.set('find', term ? [term] : []);
    searchHandlers.forEach((handler) => handler(term));
    report();
  }

  // What survives all three narrowings: the legend band, the find box and the Tags finder.
  /** @param {Element} node */
  function receded(node) {
    return ['is-filtered', 'is-searched-out', 'is-unfocused'].some((name) => node.classList.contains(name));
  }

  /** @param {Element[]} nodes */
  function shown(nodes) {
    return nodes.filter((node) => !receded(node));
  }

  /* Whether anything is left after both filters, and how many rows the table still holds.
   *
   * Counted over the two classes together rather than over the search alone: with a band picked
   * and a name typed, a search that matches only racks in another band leaves the room empty,
   * and the box has to say so or it looks like a plan that failed to load. */
  function report() {
    // A cable recedes unless every object it joins is on show, which is the rule the 3D room keeps.
    joining.forEach(function ({ element, kind, item }) {
      element.classList.toggle(
        'is-receded',
        kind.ends(item).some((key) => !drawnByKey.has(key) || receded(drawnByKey.get(key).element))
      );
    });
    const found = findable(drawn).map(({ element }) => element);
    if (findBox) findBox.classList.toggle('is-empty', Boolean(term) && shown(found).length === 0);
    if (rowCount) {
      const visible = shown(rows).length;
      rowCount.textContent = visible === rows.length ? String(rows.length) : `${visible} of ${rows.length}`;
    }
  }

  if (find) {
    find.addEventListener('input', function () {
      term = find.value.trim().toLowerCase();
      applySearch();
    });
    // A term carried in the URL, from a reload or a shared link.
    term = (state.get('find')[0] || '').trim().toLowerCase();
    find.value = term;
  }

  // A band was picked or cleared, so the "nothing matches" message and the row count may have
  // changed even though the term did not.
  document.addEventListener(EVENTS.FILTER, function (event) {
    if (event.detail.group === 'racks') report();
  });

  // Tags, or a custom field offered as a filter: any finder on this page narrows the racks.
  document.addEventListener(EVENTS.FINDER, report);

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape' || !term) return;
    term = '';
    if (find) find.value = '';
    applySearch();
  });

  /* ----------------------------------------------------------------------
   * Sorting the table
   *
   * Every cell that sorts carries its value in `data-sort-value`, so a column of "38% · 12U
   * free" sorts on 38 rather than on its text. Names sort naturally, so R2 comes before R10, and
   * an empty value sorts last whichever way round, because "no data" is never the answer to
   * "which is fullest" or "which is emptiest".
   * ------------------------------------------------------------------- */

  /** @param {HTMLElement} header */
  function sortBy(header) {
    const headers = /** @type {HTMLElement[]} */ (Array.from(header.parentNode.children));
    const index = headers.indexOf(header);
    const direction = header.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
    const numeric = header.dataset.sort === 'number';
    headers.forEach((th) => th.dataset.sort && th.setAttribute('aria-sort', 'none'));
    header.setAttribute('aria-sort', direction);

    /** @param {Element} row */
    const sortValueOf = (row) => row.children[index].dataset.sortValue || '';
    const sign = direction === 'ascending' ? 1 : -1;
    rows.sort(function (a, b) {
      const x = sortValueOf(a);
      const y = sortValueOf(b);
      if (!x || !y) return x === y ? 0 : x ? -1 : 1;
      const order = numeric ? Number(x) - Number(y) : x.localeCompare(y, undefined, { numeric: true });
      return order * sign;
    });
    const body = table.tBodies[0];
    rows.forEach((row) => body.appendChild(row));
  }

  if (table) {
    table.querySelectorAll('th[data-sort] button').forEach(function (button) {
      button.addEventListener('click', () => sortBy(button.closest('th')));
    });
  }

  /* ----------------------------------------------------------------------
   * The hover card
   * ------------------------------------------------------------------- */

  /* Place the card beside the object, inside the plan.
   *
   * Measured against the plan rather than the page, so scrolling does not leave it behind, and
   * flipped to the other side when it would run off an edge: a rack against the right-hand wall
   * is exactly the one whose card would otherwise be half off screen. */
  /** @param {Element} element */
  function place(element) {
    const box = element.getBoundingClientRect();
    const frame = plan.getBoundingClientRect();
    const card = hover.getBoundingClientRect();
    const gap = 12;

    let left = box.right - frame.left + gap;
    if (left + card.width > frame.width) left = box.left - frame.left - card.width - gap;
    left = Math.max(0, Math.min(left, frame.width - card.width));

    let top = box.top - frame.top + box.height / 2 - card.height / 2;
    top = Math.max(0, Math.min(top, frame.height - card.height));

    hover.style.left = `${left}px`;
    hover.style.top = `${top}px`;
  }

  /* Light what joins one object, or what joins none: a rack's runs to other racks and its exits. */
  /** @param {import('lens/kinds').PlanItem | null} entry */
  function lightJoins(entry) {
    const key = entry ? entry.key : null;
    joining.forEach(function ({ element, kind, item }) {
      element.classList.toggle('is-lit', key !== null && kind.ends(item).includes(key));
    });
  }

  /* What hovering an object shows. The same card the world map uses, for the same reason: at plan
   * scale a cabinet is a box with a name in it, and "which of these is the one I want" is not
   * answered by a name. */
  /** @param {import('lens/kinds').PlanItem} entry */
  function show(entry) {
    hover.innerHTML = cardHtml(entry.kind.card(entry.item));
    hover.hidden = false;
    // Placed after the content is in, so the measurement is of the card that will be shown
    // rather than of the one before it.
    place(entry.element);
    lightJoins(entry);
  }

  function hide() {
    hover.hidden = true;
    lightJoins(null);
  }

  /* The object an event is about, if the plan shows a card for it. Keyboard focus lands on the
   * link around a rack rather than on the rack itself, so a focus event is looked up inside its
   * target as well as above it. */
  /**
   * @param {Element} target
   * @param {{ inside?: boolean }} [options]
   */
  function hoveredOf(target, { inside = false } = {}) {
    const element =
      target.closest(ANY_KIND) || (inside && target.querySelector ? target.querySelector(ANY_KIND) : null);
    const entry = element ? drawnByElement.get(element) : null;
    return entry?.kind.hovered ? entry : null;
  }

  if (hover && plan) {
    svg.addEventListener('pointerover', function (event) {
      const entry = hoveredOf(/** @type {Element} */ (event.target));
      if (entry && !receded(entry.element) && !svg.classList.contains('is-panning')) show(entry);
    });
    svg.addEventListener('pointerout', function (event) {
      const entry = hoveredOf(/** @type {Element} */ (event.target));
      if (entry && !entry.element.contains(/** @type {Node | null} */ (event.relatedTarget))) hide();
    });
    // The keyboard gets the same card: a plan whose detail is only reachable with a pointer is a
    // plan half the people using it cannot read.
    svg.addEventListener('focusin', function (event) {
      const entry = hoveredOf(/** @type {Element} */ (event.target), { inside: true });
      if (entry) show(entry);
    });
    svg.addEventListener('focusout', hide);
    svg.addEventListener('pointerleave', hide);
  }

  /* ----------------------------------------------------------------------
   * 3D or 2D
   *
   * Both are on the page from the start, so switching costs no request and keeps everything the
   * reader has narrowed: the legend, the finders and the find box act on the plan's racks and
   * on the table, and the 3D room reads the same picks. The choice is kept in the URL hash with
   * the rest, so a reload or a shared link opens the same view.
   * ------------------------------------------------------------------- */

  const views = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-lens-floor-panel]'));
  const switches = /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll('[data-lens-floor-view]'));

  /* Show one view. `keep` records it in the URL; a view the page fell back to is not the
     reader's choice, and keeping it would open the plan again after 3D has been fixed. */
  /**
   * @param {string} name
   * @param {{ keep?: boolean }} [options]
   */
  function showView(name, { keep = true } = {}) {
    views.forEach((view) => (view.hidden = view.dataset.lensFloorPanel !== name));
    switches.forEach(function (button) {
      const on = button.dataset.lensFloorView === name;
      button.classList.toggle('active', on);
      button.setAttribute('aria-pressed', String(on));
    });
    if (keep) state.set('view', name === '2d' ? ['2d'] : []);
    if (hover) hide();
  }

  switches.forEach(function (button) {
    button.addEventListener('click', () => showView(button.dataset.lensFloorView));
  });

  /** @type {FloorPlan} */
  const floorPlan = {
    searchTerm: () => term,
    onSearch: (handler) => searchHandlers.push(handler),
    matchesSearch: matches,
    /* The 3D room could not be drawn. The plan takes its place, and the 3D button keeps the
       reason, so the switch does not look broken. */
    unavailable(reason) {
      switches.forEach(function (button) {
        if (button.dataset.lensFloorView !== '3d') return;
        button.disabled = true;
        button.title = reason;
      });
      showView('2d', { keep: false });
    },
  };

  showView(state.get('view')[0] === '2d' ? '2d' : '3d');
  applySearch();
  return floorPlan;
}

const state = startViewState();
const legend = setupLegends(state);
const finder = setupFinders(state);
const exporter = setupExport();
document
  .querySelectorAll('svg[data-lens-zoomable]')
  .forEach((svg) => makeZoomable(/** @type {SVGSVGElement} */ (svg), { state }));
const plan = setupFloorPlan(state);
const config = readConfig('lens-floor3d-config');
if (plan && config) startFloor3d(config, { state, plan, legend, finder, exporter });
// Last, so the bands and ticks the link carries reach every listener above like a click.
legend.restore();
finder.restore();
