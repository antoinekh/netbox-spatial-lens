/*
 * The column beside the rack drawing, and the find box above it. `startRack` starts the rack page:
 * this column first, then the drawing, which loads Three.js only once it draws.
 *
 * The drawing (`rack3d.js`) owns the scene and the selection; this owns what a selection shows
 * beside it: the port allocation narrowed to one device, that device's cabling, the reservation
 * card, the path of a traced port, and the cable count. The drawing tells it what is selected
 * with `show`, and hears about a click on a cabling row through `onPick`. Kept apart from the
 * drawing because none of it needs Three.js, and all of it has to work when the drawing cannot
 * be loaded.
 *
 * The page already holds every state the column can be in, so a selection costs no request. The
 * one exception is a trace, which is fetched once per port and cached.
 */
import { escapeHtml, readConfig, requiredElement } from 'lens/core';
import { startRack3d } from 'lens/rack3d';

/**
 * What the reader has selected in the rack: a device, a cable or a reserved band, by its id.
 * @typedef {{ type: 'device' | 'cable' | 'reservation', id: string }} Selection
 */

/**
 * What the drawing lit for a selection: the cables, and the name and the link of a selected device.
 * @typedef {{ cableIds?: Set<string> | null, label?: string, url?: string | null }} Related
 */

/**
 * Told the cable a cabling row stands for, and the port to trace it from, when the row is clicked.
 * @typedef {(type: Selection['type'], id: string, termination: string) => void} PickHandler
 */

/**
 * @typedef {object} RackPanel
 * @property {(selection: Selection | null, related?: Related) => void} show
 * @property {(termination: string) => void} showTrace
 * @property {() => void} hideTrace
 * @property {(target: Element) => boolean} ownsClick
 * @property {() => boolean} prefersReducedMotion
 * @property {(handler: PickHandler) => void} onPick
 * @property {() => string} searchTerm
 * @property {(handler: (term: string) => void) => void} onSearch
 * @property {() => void} clearSearch
 * @property {(name: string, assetTag?: string) => boolean} matchesSearch
 * @property {(shown: number) => void} reportShown
 */

/**
 * @param {import('lens/state').ViewState} state
 * @returns {RackPanel | null}
 */
export function setupRackPanel(state) {
  /** @type {import('contracts/rack_panel_config').RackPanelConfig | null} */
  const config = readConfig('lens-rack-config');
  if (!config) return null;

  const scopeLabel = document.querySelector('[data-lens-scope]');
  const allocBlocks = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-lens-alloc]'));
  const cablingBlocks = /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-lens-cabling]'));
  const reservationPanels = /** @type {NodeListOf<HTMLElement>} */ (
    document.querySelectorAll('[data-lens-reservation]')
  );
  const traceCard = requiredElement(document, '[data-lens-trace-card]');
  const traceBody = requiredElement(traceCard, '[data-lens-trace]');
  const traceSummary = requiredElement(traceCard, '[data-lens-trace-summary]');
  const traceUrlTemplate = config.traceUrl;

  /** @type {Map<string, import('contracts/trace').Trace>} */
  const traceCache = new Map();
  // Only the newest request may write to the panel. Clicking along a row of ports fires
  // several, and without this the slowest one wins and the panel shows the wrong path.
  let traceToken = 0;

  /** @type {PickHandler[]} */
  const pickHandlers = [];
  /** @type {((term: string) => void)[]} */
  const searchHandlers = [];

  function prefersReducedMotion() {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  /* ----------------------------------------------------------------------
   * What a selection shows
   * ------------------------------------------------------------------- */

  /* The Cabling badge counts what is currently lit, not what the rack holds.
   *
   * Dimming alone was too quiet to notice: the list still looked like nineteen rows. Saying
   * "2 of 19" is what makes the selection legible without hiding the rest of the rack, which
   * is still worth seeing as context. */
  /** @param {number | null} shown */
  function showCableCount(shown) {
    const badge = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-cable-count]'));
    if (!badge) return;
    const total = badge.dataset.lensCableCount ?? '';
    badge.textContent = shown === null ? total : `${shown} of ${total}`;
    badge.classList.toggle('text-bg-primary', shown !== null);
    badge.classList.toggle('text-bg-secondary', shown === null);
  }

  /* Which cabling block is on screen: one device's, or the whole rack's.
   *
   * Narrowing rather than dimming, because a faded list of nineteen rows still reads as
   * nineteen rows. A device with no block of its own falls back to the rack. */
  /** @param {string} key */
  function showCabling(key) {
    const target = document.querySelector(`[data-lens-cabling="${key}"]`) ? key : 'rack';
    cablingBlocks.forEach(function (block) {
      block.hidden = block.dataset.lensCabling !== target;
    });
  }

  /** @param {string | null} id */
  function showReservation(id) {
    reservationPanels.forEach(function (panel) {
      panel.hidden = panel.dataset.lensReservation !== String(id);
    });
  }

  /**
   * @param {string} key
   * @param {string} label
   * @param {string | null} [url]
   */
  function showAlloc(key, label, url) {
    // A device with no ports has no block of its own, so fall back rather than showing
    // an empty panel.
    const target = document.querySelector(`[data-lens-alloc="${key}"]`) ? key : 'rack';
    allocBlocks.forEach(function (block) {
      block.hidden = block.dataset.lensAlloc !== target;
    });
    if (!scopeLabel) return;
    // The link is the visible way into a selected device, which a double click also opens.
    if (target !== 'rack' && url) {
      const link = document.createElement('a');
      link.href = url;
      link.textContent = 'Open the device';
      scopeLabel.replaceChildren(`${label} · `, link);
    } else {
      scopeLabel.textContent = target === 'rack' ? 'whole rack' : label;
    }
  }

  /* The cabling rows of the selection lit, the rest dimmed.
   *
   * A row matches on its cable alone. It used to also match when either of its ends was among
   * the devices lit by the selection, which includes the far end of every cable the selection
   * touches. In a top-of-rack layout that set holds the switch and the PDU, and every row in
   * the rack terminates on one of those, so selecting any server lit up the whole list. */
  /**
   * @param {Selection | null} selection
   * @param {Set<string> | null} cableIds
   */
  function markRows(selection, cableIds) {
    document.querySelectorAll('.lens-cable').forEach(function (row) {
      row.classList.remove('is-selected', 'is-related', 'is-dimmed');
      if (!selection) return;
      const cableId = row.dataset.cableId;
      if (!cableId || !cableIds?.has(cableId)) {
        row.classList.add('is-dimmed');
        return;
      }
      const primary = selection.type === 'cable' && selection.id === cableId;
      row.classList.add(primary ? 'is-selected' : 'is-related');
    });
  }

  /* Show a selection beside the drawing.
   *
   * `selection` is null, or { type: 'device' | 'cable' | 'reservation', id }. `cableIds` is the
   * set of cables the drawing lit for it, and `label` and `url` name and link a selected device
   * in the allocation card's header. */
  /**
   * @param {Selection | null} selection
   * @param {Related} [related]
   */
  function show(selection, { cableIds = null, label = 'device', url = null } = {}) {
    showReservation(selection && selection.type === 'reservation' ? selection.id : null);
    markRows(selection, cableIds);

    if (selection && selection.type === 'device') {
      showAlloc(selection.id, label, url);
      showCabling(selection.id);
    } else {
      showAlloc('rack', 'whole rack');
      showCabling('rack');
    }
    showCableCount(selection && selection.type !== 'reservation' && cableIds ? cableIds.size : null);
  }

  /* ----------------------------------------------------------------------
   * Tracing
   * ------------------------------------------------------------------- */

  /** @param {string} termination */
  function traceUrl(termination) {
    const [type, id] = termination.split('/');
    return traceUrlTemplate.replace('APP.MODEL', type).replace(/\/0\/$/, `/${id}/`);
  }

  function hideTrace() {
    traceToken += 1;
    traceCard.hidden = true;
    traceBody.innerHTML = '';
    traceSummary.textContent = '';
  }

  /* Bring the path into view when it opens off screen.
   *
   * The card sits above the cabling card, so a cable picked from the bottom of that list opened
   * its path somewhere above the fold and the click appeared to do nothing. Scrolled only as far
   * as needed, so a trace started from the drawing does not move the page at all. */
  function revealTrace() {
    const box = traceCard.getBoundingClientRect();
    if (box.top >= 0 && box.top < window.innerHeight - 80) return;
    traceCard.scrollIntoView({ block: 'nearest', behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
  }

  /** @param {import('contracts/trace').Trace} data */
  function renderTrace(data) {
    traceCard.hidden = false;
    traceSummary.textContent = data.complete ? `reaches ${data.reaches}` : 'path is incomplete';
    traceSummary.classList.toggle('text-warning', !data.complete);

    if (!data.hops.length) {
      traceBody.innerHTML = '<p class="text-muted mb-0">Nothing is cabled to this port.</p>';
      return;
    }

    const rows = data.hops.map(function (hop) {
      // The rack is named only when the hop leaves this one, so an in-rack path is not
      // repeated on every line.
      const rack = hop.rack ? `<span class="badge text-bg-secondary">${escapeHtml(hop.rack)}</span>` : '';
      const from = hop.from.device
        ? `${escapeHtml(hop.from.device)} · ${escapeHtml(hop.from.label)}`
        : escapeHtml(hop.from.label);
      const to = hop.to.device
        ? `${escapeHtml(hop.to.device)} · ${escapeHtml(hop.to.label)}`
        : escapeHtml(hop.to.label);
      return (
        `<li class="lens-hop lens-hop--${escapeHtml(hop.kind)}">` +
        `<span class="lens-hop__index">${hop.index}</span>` +
        `<span class="lens-hop__from">${from}</span>` +
        '<i class="mdi mdi-arrow-right text-muted"></i>' +
        `<span class="lens-hop__to">${to} ${rack}</span>` +
        '</li>'
      );
    });

    traceBody.innerHTML =
      `<p class="text-muted small mb-2">From ${escapeHtml(data.origin.device)} · ` +
      `${escapeHtml(data.origin.label)}</p><ol class="lens-hops">${rows.join('')}</ol>` +
      (data.complete
        ? ''
        : '<p class="text-muted small mb-0 mt-2">The path stops at an uncabled ' +
          'pass-through port, so where it goes next is not recorded.</p>');
  }

  /** @param {string} termination */
  async function showTrace(termination) {
    if (!termination || termination.endsWith('/None')) return hideTrace();

    const token = ++traceToken;
    const known = traceCache.get(termination);
    if (known) {
      renderTrace(known);
      return revealTrace();
    }

    traceCard.hidden = false;
    traceSummary.textContent = 'tracing...';
    traceBody.innerHTML = '';
    revealTrace();
    try {
      const response = await fetch(traceUrl(termination), { credentials: 'same-origin' });
      if (!response.ok) throw new Error(String(response.status));
      const data = /** @type {import('contracts/trace').Trace} */ (await response.json());
      traceCache.set(termination, data);
      if (token === traceToken) renderTrace(data);
    } catch (error) {
      if (token !== traceToken) return;
      traceCard.hidden = false;
      traceSummary.textContent = '';
      traceBody.innerHTML = '<p class="text-muted mb-0">The path could not be read. See the console.</p>';
      console.error('netbox-spatial-lens could not trace:', error);
    }
  }

  /* ----------------------------------------------------------------------
   * Clicks on the column
   * ------------------------------------------------------------------- */

  /** @param {Element} row */
  function pick(row) {
    const { cableId, termination = '' } = row.dataset;
    if (cableId) pickHandlers.forEach((handler) => handler('cable', cableId, termination));
  }

  document.addEventListener('click', function (event) {
    const row = /** @type {Element} */ (event.target).closest('.lens-cable');
    if (row) pick(row);
  });

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    const row = /** @type {Element} */ (event.target).closest('.lens-cable');
    if (!row) return;
    event.preventDefault();
    pick(row);
  });

  /* Whether a click landed on the column or on a legend, rather than on empty page.
   *
   * `.lens-legend` is here because picking a band is an act on the drawing, not a click on
   * empty space beside it: left out, choosing a band cleared whatever was selected. */
  /** @param {Element} target */
  function ownsClick(target) {
    return Boolean(target.closest('.lens-cables, .lens-alloc, .lens-legend, [data-lens-reservation]'));
  }

  /* ----------------------------------------------------------------------
   * The find box
   *
   * The floor's box, over the same problem one zoom in: reading a name off a 48U cabinet by
   * eye is what hunting a cabinet in a room of fifty is out there. The drawing fades rather than
   * hides, so a device keeps its position in the rack, and it composes with the legend band
   * and the selection instead of replacing either.
   * ------------------------------------------------------------------- */

  const find = /** @type {HTMLInputElement | null} */ (document.querySelector('[data-lens-find]'));
  // The box, not the input inside it: the stylesheet draws the warning on the bordered label.
  const findBox = find ? find.closest('.lens-find') : null;
  // A term carried in the URL, from a reload or a shared link.
  let term = (state.get('find')[0] || '').trim().toLowerCase();
  if (find) find.value = term;

  /** @param {string} value */
  function setTerm(value) {
    term = value;
    state.set('find', term ? [term] : []);
    searchHandlers.forEach((handler) => handler(term));
  }

  if (find) {
    find.addEventListener('input', () => setTerm(find.value.trim().toLowerCase()));
  }

  return {
    show: show,
    showTrace: showTrace,
    hideTrace: hideTrace,
    ownsClick: ownsClick,
    prefersReducedMotion: prefersReducedMotion,
    // fn('cable', cableId, termination) when a cabling row is clicked.
    onPick: (handler) => pickHandlers.push(handler),

    searchTerm: () => term,
    onSearch: (handler) => searchHandlers.push(handler),
    clearSearch: function () {
      if (find) find.value = '';
      setTerm('');
    },
    // A name or an asset tag: the label on the device, or the sticker on its front.
    matchesSearch: (name, assetTag) =>
      !term || (name || '').toLowerCase().includes(term) || (assetTag || '').toLowerCase().includes(term),
    /* Whether anything is left after every filter.
     *
     * Counted over all of them together rather than over the search alone: with a band picked
     * and a name typed, a search matching only devices in another band leaves the cabinet empty,
     * and the box has to say so or it looks like a drawing that failed to load. */
    reportShown: function (shown) {
      if (findBox) findBox.classList.toggle('is-empty', Boolean(term) && shown === 0);
    },
  };
}

/**
 * The rack page's drawing: the column beside it, then the rack in 3D.
 * @param {import('lens/page').SharedParts} parts
 */
export function startRack(parts) {
  const panel = setupRackPanel(parts.state);
  const config = readConfig('lens-rack3d-config');
  if (panel && config) startRack3d(config, { ...parts, panel });
}
