/*
 * What the reader has narrowed a drawing to, kept in the URL hash.
 *
 * The colouring is in the query string, because the server draws it. Picked bands, ticked rows
 * and the find box are the browser's own business, and they used to be lost on every reload and
 * could not be sent to anybody. The hash keeps them without a request, and a copied link opens
 * the drawing narrowed the same way.
 *
 * One key can hold several values (`band-racks=a&band-racks=b`), so a value never has to be
 * escaped against a separator of our own. Started by the pages that keep it; the layout editor
 * reads a hash of its own and does not.
 */

/**
 * @typedef {object} ViewState
 * @property {(key: string) => string[]} get
 * @property {(key: string, values?: string[], except?: Iterable<Element>) => void} set Keeps `values`; the
 *   links in `except` do not carry them, until the next `except` given for `key`.
 */

/** @returns {ViewState} */
export function startViewState() {
  // Safari refuses a page that rewrites its address more than 100 times in 30 seconds, and a
  // camera being turned asks for a write on every frame.
  const WRITE_EVERY = 500;

  // The only copy every reader sees. The address follows it at once, then at most once every
  // WRITE_EVERY while it keeps changing, so a reload right after a click still finds the click.
  const state = new URLSearchParams(window.location.hash.slice(1));
  /** @type {ReturnType<typeof setTimeout> | null} */
  let writing = null;
  let written = -Infinity;

  function writeAddress() {
    if (writing !== null) clearTimeout(writing);
    writing = null;
    written = Date.now();
    const hash = state.toString();
    const url = `${window.location.pathname}${window.location.search}${hash ? `#${hash}` : ''}`;
    window.history.replaceState(window.history.state, '', url);
  }

  // A link pasted into a tab that already shows this page changes the hash and loads nothing, so
  // the page is loaded again to read it. Our own writes replace the state and do not fire this.
  window.addEventListener('hashchange', () => window.location.reload());
  // Coming back to this page opens the address of its history entry, so the last change of a
  // burst is written as the page goes.
  window.addEventListener('pagehide', () => writing && writeAddress());

  /* A link that reloads the page with another query string (a colouring, the cable runs) would
   * drop the hash with it, and the reader's Colour face, 2D view or names would fall back. Such a
   * link says so with `data-lens-keep-state`, and a colouring names in `data-lens-drop-bands` the
   * legend it recolours, whose picked bands are read off the old colouring and mean nothing in the
   * new one. The links are rewritten on every write, not on a click, because a middle click or
   * "Open link in new tab" follows the link without one. */
  const links = /** @type {NodeListOf<HTMLAnchorElement | SVGAElement>} */ (
    document.querySelectorAll('a[data-lens-keep-state]')
  );

  // For a key, the links that leave it out.
  /** @type {Map<string, Set<Element>>} */
  const exceptions = new Map();

  /** @param {HTMLAnchorElement | SVGAElement} link */
  function droppedBy(link) {
    const groups = (link.dataset.lensDropBands || '').split(' ').filter(Boolean);
    const dropped = groups.map((group) => `band-${group}`);
    exceptions.forEach((left, key) => left.has(link) && dropped.push(key));
    return dropped;
  }

  /** @param {string[]} dropped */
  function keptWithout(dropped) {
    const kept = new URLSearchParams();
    state.forEach(function (value, key) {
      if (!dropped.includes(key)) kept.append(key, value);
    });
    return kept.toString();
  }

  function carryState() {
    /** @type {Map<string, string>} */
    const hashes = new Map();
    links.forEach(function (link) {
      const dropped = droppedBy(link);
      const same = dropped.join(' ');
      let hash = hashes.get(same);
      if (hash === undefined) {
        hash = keptWithout(dropped);
        hashes.set(same, hash);
      }
      // The attribute, since a link inside a drawing is an SVG one and has no `hash` to set.
      const [address] = (link.getAttribute('href') || '').split('#');
      link.setAttribute('href', hash ? `${address}#${hash}` : address);
    });
  }

  carryState();

  return {
    get: function (key) {
      return state.getAll(key);
    },
    set: function (key, values, except) {
      const next = (values || []).map(String);
      const now = state.getAll(key);
      if (except) exceptions.set(key, new Set(except));
      // A camera gliding to a preset asks for the same value on every frame.
      if (now.length === next.length && now.every((value, i) => value === next[i])) {
        if (except) carryState();
        return;
      }
      state.delete(key);
      next.forEach((value) => state.append(key, value));
      carryState();
      if (writing) return;
      const wait = written + WRITE_EVERY - Date.now();
      if (wait <= 0) writeAddress();
      else writing = setTimeout(writeAddress, wait);
    },
  };
}
