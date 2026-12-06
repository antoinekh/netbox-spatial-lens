/*
 * World map.
 *
 * One renderer: a MapLibre globe. It needs WebGL, and MapLibre itself, which is loaded from the
 * `map_js` and `map_css` settings. Tiles are optional: without a tile server the globe is drawn
 * on a plain ground, with the same sites and circuits on it. Where the map cannot run, the page
 * says which of the two is missing; the figures, the legends and the finders work either way.
 *
 * Clicking a site goes into it. Clicking a circuit highlights it and both of its ends, and
 * ticking a single site in the Sites finder highlights every circuit reaching it.
 */

import { cardHtml } from 'lens/cards';
import { EVENTS, errorText, readConfig, requiredElement } from 'lens/core';
import { CIRCUIT, SITE } from 'lens/kinds';

/** @typedef {import('contracts/map_config').MapNode} MapNode */
/** @typedef {import('contracts/map_config').MapLink} MapLink */

/**
 * A circuit with both of its ends on the map.
 * @typedef {{ link: MapLink, a: MapNode, z: MapNode }} Line
 */

/**
 * What the reader has selected on the map: a site or a circuit, by its key, and where on the map
 * they clicked, if they did.
 * @typedef {{ type: 'node' | 'link', id: string, at?: import('maplibre-gl').LngLatLike }} WorldSelection
 */

/**
 * @param {HTMLElement} mapEl
 * @param {import('contracts/map_config').MapConfig} config
 * @param {{ finder: import('lens/finder').Finders, exporter: import('lens/export').Exporter }} page
 */
function setupWorld(mapEl, config, { finder, exporter }) {
  const message = requiredElement(document, '[data-lens-map-message]');
  // Handed down from palette.py, so the map, the legend and the server agree. The dark theme has
  // its own label and highlight colours, because its ground is dark.
  const palette = isDark() ? { ...config.colours, ...config.colours.dark } : config.colours;

  // The estate, indexed once: node key -> node, and circuit id -> { link, a, z } for every
  // circuit with both ends on the map.
  /** @type {Record<string, MapNode>} */
  const byKey = {};
  config.nodes.forEach((node) => {
    byKey[node.key] = node;
  });
  /** @type {Map<string, Line>} */
  const lines = new Map();
  config.links.forEach((link) => {
    const a = byKey[link.a];
    const z = byKey[link.z];
    if (a && z) lines.set(String(link.id), { link, a, z });
  });

  // The globe once the estate is on it, and null until then or after a failure: painting a source that has
  // not finished loading leaves it stuck.
  /** @type {import('maplibre-gl').Map | null} */
  let map = null;

  // How long to wait for MapLibre, its style or the estate before saying the map failed.
  const ASSET_TIMEOUT = 8000;

  const status = requiredElement(document, '[data-lens-world-status]');
  /** @type {WorldSelection | null} */
  let selection = null;
  // The site bands picked out, empty for all of them. Kept here rather than read back off the DOM
  // because a map feature has no DOM node of its own to carry the answer.
  /** @type {string[]} */
  let bands = [];

  // The picked provider bands, empty for all of them. A second, independent narrowing: the site
  // legend answers "which of these places" and this one "whose circuits", and a reader wanting
  // "which of my branches does Level 3 reach" needs both to hold at once.
  /** @type {string[]} */
  let circuitBands = [];

  // What the picked site bands leave on the map, or '' for nothing; one half of the status line.
  let bandStatus = '';

  // What a band is counted against: the sites, which is the figure above the map, and every
  // point only when the provider networks' own band is among the picks.
  const totalPoints = config.nodes.length;
  const totalSites = config.nodes.filter((node) => node.kind === 'site').length;
  const PROVIDER_BAND = 'lens:provider';

  /* Move the camera to the points the picked bands leave on the map, or to the whole estate when
     no band is picked, so narrowing to four sites shows the four and not the ocean between them. */
  /** @param {{ animate: boolean }} options */
  function fitToBands({ animate }) {
    if (!map) return;
    const kept = config.nodes.filter(inBand);
    const nodes = kept.length ? kept : config.nodes;
    const box = nodes.reduce(
      (bounds, node) => bounds.extend([node.lon, node.lat]),
      new window.maplibregl.LngLatBounds([nodes[0].lon, nodes[0].lat], [nodes[0].lon, nodes[0].lat])
    );
    // The legends float over the right of the map, so the points are fitted to what is left of it.
    const legends = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-legends]'));
    const covered = legends && mapEl.clientWidth > legends.offsetWidth * 3 ? legends.offsetWidth + 24 : 0;
    map.fitBounds(box, {
      padding: { top: 60, bottom: 60, left: 60, right: 60 + covered },
      maxZoom: 9,
      animate: animate && !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    });
  }

  /* Whether a node survives the legend filter.
   *
   * Two filters act on this map and they compose rather than replace: picking a group narrows
   * the map to it, and selecting a site or a circuit then lights the paths inside that group.
   * A node failing the band is receded whatever the selection says about it. */
  /** @param {MapNode} node */
  function inBand(node) {
    return !bands.length || bands.includes(node.band);
  }

  /* Whether a circuit survives the provider filter. The provider legend keys its bands on the
   * provider names. */
  /** @param {MapLink} link */
  function inCircuitBand(link) {
    return !circuitBands.length || circuitBands.includes(link.band);
  }

  /**
   * @param {string} group
   * @param {string} id
   */
  function inFocus(group, id) {
    return finder.inFocus(group, id);
  }

  /* The map's three states, written as feature state rather than as styles.
   *
   * MapLibre owns its geometry on the GPU and gives no per-feature handle to restyle, so the
   * paint properties are expressions written once at layer creation and each feature carries
   * `dim` and `lit` for them to read. Setting a flag on a feature is also far cheaper than
   * rebuilding a source, which is what a naive filter would do on every click. */
  /**
   * @param {'sites' | 'links'} kind
   * @param {string} key
   * @param {Record<string, boolean>} state
   */
  function paint(kind, key, state) {
    if (!map?.getSource('estate')) return;
    const id = (kind === 'sites' ? siteIds : linkIds).get(key);
    if (id === undefined) return;
    map.setFeatureState({ source: 'estate', id: id }, state);
  }

  function resetLayers() {
    lines.forEach(function (entry, key) {
      // A circuit belongs to the band only if both of its ends do, so narrowing to one group
      // leaves the links inside that group and drops the ones reaching out of it.
      const lit =
        inBand(entry.a) &&
        inBand(entry.z) &&
        inCircuitBand(entry.link) &&
        inFocus('circuits', key) &&
        inFocus('sites', entry.a.key) &&
        inFocus('sites', entry.z.key);
      paint('links', key, { dim: !lit, lit: false });
    });
    config.nodes.forEach(function (node) {
      const lit = inBand(node) && inFocus('sites', node.key);
      paint('sites', node.key, { dim: !lit, lit: false, primary: false });
    });
  }

  /* The only writer of the status line, which says what the bands leave and what the selection
     reaches, so neither message can wipe the other. */
  /** @param {string} selectionText */
  function writeStatus(selectionText) {
    status.textContent = [bandStatus, selectionText].filter(Boolean).join(' · ');
  }

  function apply() {
    document.body.classList.toggle('lens-has-selection', Boolean(selection));
    pinCircuit();
    if (!selection) {
      writeStatus('');
      resetLayers();
      return;
    }

    const { type, id } = selection;
    /** @type {Set<string>} */
    const circuitIds = new Set();
    /** @type {Set<string>} */
    const nodeKeys = new Set();

    lines.forEach(function (entry, key) {
      const hit = type === 'node' ? entry.a.key === id || entry.z.key === id : key === id;
      if (!hit) return;
      circuitIds.add(key);
      nodeKeys.add(entry.a.key);
      nodeKeys.add(entry.z.key);
    });
    if (type === 'node') nodeKeys.add(id);

    lines.forEach(function (entry, key) {
      const lit =
        circuitIds.has(key) &&
        inBand(entry.a) &&
        inBand(entry.z) &&
        inCircuitBand(entry.link) &&
        inFocus('circuits', key);
      paint('links', key, { dim: !lit, lit: lit });
    });
    config.nodes.forEach(function (node) {
      const lit = nodeKeys.has(node.key) && inBand(node) && inFocus('sites', node.key);
      paint('sites', node.key, { dim: !lit, lit: lit, primary: node.key === id });
    });

    const reached = nodeKeys.size - (type === 'node' ? 1 : 0);
    writeStatus(
      type === 'node'
        ? `${circuitIds.size} circuit${circuitIds.size === 1 ? '' : 's'}, reaching ${reached} other${reached === 1 ? '' : 's'}`
        : '1 circuit'
    );
  }

  /* The only writer of `selection`: null, or the site or circuit picked, with `at`, where on the
     map the reader clicked, if they did, so the card of a selected circuit opens there. */
  /** @param {WorldSelection | null} next */
  function setSelection(next) {
    selection = next;
    apply();
  }

  // A target state, so a second click on the selected site or circuit keeps it and its card.
  /**
   * @param {WorldSelection['type']} type
   * @param {string} id
   * @param {WorldSelection['at']} [at]
   */
  function select(type, id, at) {
    if (selection && selection.type === type && selection.id === id) return;
    setSelection({ type, id, at });
  }

  /* Clicking away from the map clears the selection.
   *
   * The legend and the finders are in this list because using either is an act on the map, not a
   * click on empty space beside it. Left out, this handler ran straight after them and undid what
   * they had just done: a band lost the status line it had written, and ticking a single site in a
   * finder selected it and then cleared the selection in the same click, so it never traced. */
  document.addEventListener('click', function (event) {
    if (!(/** @type {Element} */ (event.target).closest('.lens-map, .lens-legend, [data-lens-finder]')))
      setSelection(null);
  });

  document.addEventListener(EVENTS.FILTER, function (event) {
    if (event.detail.group === 'circuits') {
      circuitBands = event.detail.bands;
      apply();
      return;
    }
    if (event.detail.group !== 'sites') return;
    bands = event.detail.bands;
    const total = bands.includes(PROVIDER_BAND) ? `${totalPoints} points` : `${totalSites} sites`;
    bandStatus = bands.length ? `${event.detail.label}: ${event.detail.count} of ${total}` : '';
    apply();
    fitToBands({ animate: true });
  });

  /* ----------------------------------------------------------------------
   * The finders
   *
   * The control itself is `finder.js`, shared with the rack. This is only what the map has to
   * do that a class on an element cannot: the markers and links are drawn on a canvas, so a
   * pick has to be repainted rather than restyled.
   *
   * Ticking one thing also selects it, which traces it and pans the map there, because that is
   * the only case where a single path exists to show. Ticking several narrows the map to them.
   * ------------------------------------------------------------------- */

  document.addEventListener(EVENTS.FINDER, function (event) {
    const { group, picked } = event.detail;

    if (picked.length === 1) {
      const only = picked[0];
      select(group === 'sites' ? 'node' : 'link', only);
      const node = group === 'sites' ? byKey[only] : null;
      if (map && node) map.panTo([node.lon, node.lat]);
    } else if (selection) {
      setSelection(null);
    } else {
      resetLayers();
    }
  });

  const legends = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-legends]'));
  const legendsToggle = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-legends-toggle]'));
  if (legends && legendsToggle) {
    legendsToggle.addEventListener('click', function () {
      const collapsed = legends.classList.toggle('is-collapsed');
      legendsToggle.setAttribute('aria-expanded', String(!collapsed));
      legendsToggle.title = collapsed ? 'Show the legends' : 'Hide the legends';
    });
  }

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && selection) setSelection(null);
  });

  /* ------------------------------------------------------------------------
   * The map
   * --------------------------------------------------------------------- */

  // The card of the selected circuit, drawn from `selection` and never written back to it except
  // by its own close button.
  /** @type {import('maplibre-gl').Popup | null} */
  let pinned = null;

  function closedByReader() {
    pinned = null;
    setSelection(null);
  }

  /* Keep the card of the selected circuit on the map, and take it away with the selection. */
  function pinCircuit() {
    if (pinned) {
      // MapLibre fires `close` on remove() too, and that is not the reader closing the card.
      pinned.off('close', closedByReader);
      pinned.remove();
      pinned = null;
    }
    const current = selection;
    const entry = current?.type === 'link' ? lines.get(current.id) : null;
    if (!map || !current || !entry) return;
    // A circuit ticked in the finder has no click to open at, so its card opens between its ends.
    const at = current.at || [(entry.a.lon + entry.z.lon) / 2, (entry.a.lat + entry.z.lat) / 2];
    pinned = new maplibregl.Popup({ closeOnClick: false, className: 'lens-card lens-card--pinned', offset: 12 })
      .setLngLat(at)
      .setHTML(cardHtml(CIRCUIT.card({ ...entry, pinned: true })))
      .addTo(map);
    pinned.on('close', closedByReader);
  }

  /* Handlers before the URL, and a timeout after it.
   *
   * Assigning href or src starts the fetch, so a handler attached afterwards can miss a load
   * that finishes first: the promise then never settles and the page waits for a map that has
   * already arrived. The timeout covers the other end, a host that accepts the connection and
   * never answers, so a slow network ends in a message instead of a page that waits for ever. */
  /**
   * @param {'link' | 'script'} tag
   * @param {string} url
   * @param {Record<string, string>} attrs
   * @returns {Promise<void>}
   */
  function loadAsset(tag, url, attrs) {
    return new Promise(function (resolve, reject) {
      const el = document.createElement(tag);
      Object.assign(el, attrs);
      el.onload = () => resolve();
      el.onerror = () => reject(new Error(`could not load ${url}`));
      const timer = setTimeout(() => reject(new Error(`timed out loading ${url}`)), ASSET_TIMEOUT);
      const settle = () => clearTimeout(timer);
      el.addEventListener('load', settle);
      el.addEventListener('error', settle);
      document.head.appendChild(el);
      // Last, so nothing can complete before the listeners above are in place.
      if (el instanceof HTMLLinkElement) el.href = url;
      else el.src = url;
    });
  }

  /* A basemap may ship a light and a dark style. NetBox marks its theme on <html>, so the map
     can follow it rather than being a bright rectangle in a dark page. */
  function tileUrl() {
    if (!config.tileUrl.includes('{theme}')) return config.tileUrl;
    return config.tileUrl.replace('{theme}', isDark() ? 'dark' : 'light');
  }

  function isDark() {
    return document.documentElement.dataset.bsTheme === 'dark' || document.documentElement.classList.contains('dark');
  }

  /* Whether this browser can draw the map at all, asked before anything is downloaded. */
  function hasWebGL() {
    try {
      const canvas = document.createElement('canvas');
      return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl'));
    } catch {
      return false;
    }
  }

  /* A style built here rather than fetched from a style server.
   *
   * The plugin's one basemap setting is a raster tile URL, which is what a deployment already
   * has and what an air-gapped one can point at its own server. A vector style would mean a
   * second service to run, so the globe is drawn with raster tiles reprojected onto it. With no
   * tile URL the basemap layer is left out and the globe is the plain ground alone. */
  function mapStyle() {
    const dark = isDark();
    /** @type {import('maplibre-gl').StyleSpecification} */
    const style = {
      version: 8,
      projection: { type: 'globe' },
      sources: {},
      layers: [{ id: 'ground', type: 'background', paint: { 'background-color': dark ? '#12161c' : '#f4f5f7' } }],
    };
    /* Where the letters come from.
     *
     * A raster style carries no fonts, and a symbol layer without them draws nothing and says
     * why only in the console. This is the one asset the plugin cannot serve itself, so it is a
     * setting like the tiles are: point it at your own if the estate has no egress, and the
     * names are left out if it is not set. */
    if (config.glyphs) style.glyphs = config.glyphs;
    if (config.tileUrl) {
      style.sources.basemap = {
        type: 'raster',
        tiles: [tileUrl()],
        tileSize: 256,
        maxzoom: 19,
        attribution: config.attribution,
      };
      /* A basemap is background.
       *
       * OpenStreetMap's own tiles are the only keyless ones worth having and they are drawn for
       * reading a map, not for sitting under data: full-colour roads and landuse compete with
       * the circuits over them. Desaturating gives the pale basemap without a key, a second
       * provider or a tile server of our own.
       *
       * Done here rather than as a CSS filter because MapLibre draws everything into one canvas,
       * so a filter on the element would grey the circuits with the roads. In the dark theme the
       * tiles are dropped to a third over a dark ground instead of inverted: the renderer has no
       * invert, and a faint grey map under bright circuits reads as well. */
      style.layers.push({
        id: 'basemap',
        type: 'raster',
        source: 'basemap',
        paint: {
          'raster-saturation': -1,
          'raster-opacity': dark ? 0.32 : 0.9,
          'raster-contrast': dark ? 0.1 : -0.08,
        },
      });
    }
    return style;
  }

  /* key -> the feature's numeric id.
   *
   * A feature id has to be a number. MapLibre's GeoJSON worker indexes on it, and given the
   * plugin's own keys, which are strings like "site:12", it does not fail loudly: the source
   * simply never finishes loading, so the map draws its basemap and none of the estate on it.
   * The keys therefore live in `properties` and the ids are positions in the array. */
  /** @type {Map<string, number>} */
  const siteIds = new Map();
  /** @type {Map<string, number>} */
  const linkIds = new Map();
  let nextFeatureId = 0;

  /** @returns {import('geojson').Feature[]} */
  function siteFeatures() {
    return config.nodes.map((node) => {
      const index = nextFeatureId++;
      siteIds.set(node.key, index);
      return {
        type: 'Feature',
        id: index,
        geometry: { type: 'Point', coordinates: [node.lon, node.lat] },
        properties: { key: node.key, label: node.label, colour: node.colour, radius: node.radius * 0.6 },
      };
    });
  }

  /** @returns {import('geojson').Feature[]} */
  function linkFeatures() {
    return [...lines].map(([key, { link, a, z }]) => {
      const index = nextFeatureId++;
      linkIds.set(key, index);
      return {
        type: 'Feature',
        id: index,
        geometry: {
          type: 'LineString',
          // Two points only. MapLibre draws the segment along the globe, so a transatlantic
          // circuit curves the way the earth does without a great circle computed here.
          coordinates: [
            [a.lon, a.lat],
            [z.lon, z.lat],
          ],
        },
        properties: { id: key, label: link.label, colour: link.colour, width: link.width },
      };
    });
  }

  /* Read as: dimmed by a filter, lit by a selection, or the ordinary state. Written as an
     expression because MapLibre evaluates paint on the GPU, per feature, per frame. */
  /**
   * @param {import('maplibre-gl').ExpressionInputType | import('maplibre-gl').ExpressionSpecification} dim
   * @param {import('maplibre-gl').ExpressionInputType | import('maplibre-gl').ExpressionSpecification} lit
   * @param {import('maplibre-gl').ExpressionInputType | import('maplibre-gl').ExpressionSpecification} ordinary
   * @returns {import('maplibre-gl').ExpressionSpecification}
   */
  function byState(dim, lit, ordinary) {
    return [
      'case',
      ['boolean', ['feature-state', 'dim'], false],
      dim,
      ['boolean', ['feature-state', 'lit'], false],
      lit,
      ordinary,
    ];
  }

  /** @param {import('maplibre-gl').Map} globe */
  function addLayers(globe) {
    /* One source, three layers.
     *
     * The circuits and the sites are one FeatureCollection and the layers pick their half out
     * by geometry type. Two sources would read more plainly, and the reason not to is that a
     * feature id has to be unique per source and both halves are numbered from the same
     * counter here, which keeps `paint` a single lookup rather than two that can drift. */
    globe.addSource('estate', {
      type: 'geojson',
      data: { type: 'FeatureCollection', features: linkFeatures().concat(siteFeatures()) },
    });

    globe.addLayer({
      id: 'links',
      type: 'line',
      source: 'estate',
      filter: ['==', ['geometry-type'], 'LineString'],
      layout: { 'line-cap': 'round' },
      paint: {
        'line-color': byState(['get', 'colour'], palette.highlight, ['get', 'colour']),
        'line-width': byState(['get', 'width'], ['+', ['get', 'width'], 2], ['get', 'width']),
        'line-opacity': byState(0.2, 1, 0.6),
      },
    });

    globe.addLayer({
      id: 'sites',
      type: 'circle',
      source: 'estate',
      filter: ['==', ['geometry-type'], 'Point'],
      paint: {
        'circle-radius': ['get', 'radius'],
        'circle-color': ['get', 'colour'],
        'circle-opacity': byState(0.35, 0.9, 0.85),
        'circle-stroke-color': ['get', 'colour'],
        'circle-stroke-width': ['case', ['boolean', ['feature-state', 'primary'], false], 4, 2],
        'circle-stroke-opacity': byState(0.4, 1, 1),
      },
    });

    if (!config.glyphs) return;

    /* The names, decluttered by the renderer.
     *
     * MapLibre collides symbols natively and against the basemap's own labels, so a name appears
     * wherever there is room and nowhere there is not. */
    globe.addLayer({
      id: 'site-labels',
      type: 'symbol',
      source: 'estate',
      filter: ['==', ['geometry-type'], 'Point'],
      layout: {
        'text-field': ['get', 'label'],
        'text-size': 12,
        'text-offset': [0.9, 0],
        'text-anchor': 'left',
        /* One font, not a stack.
         *
         * MapLibre asks the glyph server for the whole stack at once, comma-joined, and the
         * usual public server answers that path with an HTML 404 carrying a 200 status. The
         * renderer then parses the HTML as a protobuf, the symbol bucket throws, and it takes
         * the tile down with it: the markers disappear along with the names they were beside.
         * Asking for one font that exists is both simpler and the only thing that works. */
        'text-font': ['Open Sans Regular'],
        'text-allow-overlap': false,
        'text-optional': true,
      },
      paint: {
        'text-color': palette.label,
        'text-halo-color': palette.halo,
        'text-halo-width': 1.6,
        'text-opacity': byState(0, 1, 1),
      },
    });
  }

  /** @param {import('maplibre-gl').Map} globe */
  function bindMapEvents(globe) {
    /** @param {{ features?: import('maplibre-gl').MapGeoJSONFeature[] }} event */
    const propertiesOf = (event) => event.features?.[0]?.properties ?? null;
    const popup = new maplibregl.Popup({ closeButton: false, className: 'lens-card', offset: 12 });

    globe.on('mousemove', 'sites', function (event) {
      globe.getCanvas().style.cursor = 'pointer';
      const node = byKey[propertiesOf(event)?.key];
      if (node)
        popup
          .setLngLat([node.lon, node.lat])
          .setHTML(cardHtml(SITE.card(node)))
          .addTo(globe);
    });
    globe.on('mouseleave', 'sites', function () {
      globe.getCanvas().style.cursor = '';
      popup.remove();
    });

    // Clicking a site goes into it. This map is the outermost level, so moving
    // inward is the action the view exists for. A provider network has nowhere to go, so it
    // traces instead.
    globe.on('click', 'sites', function (event) {
      const node = byKey[propertiesOf(event)?.key];
      if (!node) return;
      if (node.url) {
        // Ctrl or Cmd opens a new tab, as on a link and in the 3D views, whose helper is in a module
        // that loads Three.js.
        const pointer = event.originalEvent;
        if (pointer.ctrlKey || pointer.metaKey) window.open(node.url, '_blank', 'noopener');
        else window.location.href = node.url;
        return;
      }
      select('node', node.key);
    });

    // A circuit ends under its site's marker, and there the pointer is on the site.
    /** @param {import('maplibre-gl').MapMouseEvent} event */
    const onSite = (event) => globe.queryRenderedFeatures(event.point, { layers: ['sites'] }).length > 0;

    globe.on('mousemove', 'links', function (event) {
      if (onSite(event)) return;
      globe.getCanvas().style.cursor = 'pointer';
      const key = String(propertiesOf(event)?.id);
      const entry = lines.get(key);
      // The selected circuit already has its card on the map.
      if (!entry || (selection && selection.type === 'link' && selection.id === key)) return popup.remove();
      popup
        .setLngLat(event.lngLat)
        .setHTML(cardHtml(CIRCUIT.card({ ...entry, pinned: false })))
        .addTo(globe);
    });
    globe.on('mouseleave', 'links', function () {
      globe.getCanvas().style.cursor = '';
      popup.remove();
    });
    globe.on('click', 'links', function (event) {
      if (onSite(event)) return;
      popup.remove();
      select('link', String(propertiesOf(event)?.id), event.lngLat);
    });
    // The page's click-away handler leaves the map out, so the map clears on its own empty spots.
    globe.on('click', function (event) {
      if (!globe.queryRenderedFeatures(event.point, { layers: ['sites', 'links'] }).length) setSelection(null);
    });
  }

  /* A failure the reader can act on, with the words to show them. Anything else thrown on the
   * way is a failure of the map itself, and gets the generic message. */
  class ReaderError extends Error {}

  async function buildMap() {
    if (!config.mapJs) {
      throw new ReaderError('The world map is turned off: the map_js setting is empty.');
    }
    if (!hasWebGL()) {
      throw new ReaderError(
        'The world map needs WebGL, and this browser has none. Turn on hardware acceleration, or use another browser.'
      );
    }

    try {
      await loadAsset('link', config.mapCss, { rel: 'stylesheet' });
      await loadAsset('script', config.mapJs, {});
    } catch (error) {
      console.warn('netbox-spatial-lens:', errorText(error));
    }
    if (!window.maplibregl) {
      throw new ReaderError(
        `The world map could not load MapLibre from ${config.mapJs}. Point the map_js and map_css settings at a copy this browser can reach.`
      );
    }

    const bounds = config.nodes.reduce(
      (box, node) => box.extend([node.lon, node.lat]),
      new maplibregl.LngLatBounds(
        [config.nodes[0].lon, config.nodes[0].lat],
        [config.nodes[0].lon, config.nodes[0].lat]
      )
    );

    /* The camera is framed after the estate is on the map, never in the constructor.
     *
     * Passing `bounds` here fits the camera before the sources exist, and on a globe an estate
     * spanning half the world fits to a zoom so low that the GeoJSON source is asked for no
     * tiles at all. It then never loads: the globe turns, and not one site is drawn on it.
     * Constructing at the centre and fitting afterwards costs one animation frame and works. */
    const globe = new maplibregl.Map({
      container: mapEl,
      style: mapStyle(),
      center: bounds.getCenter(),
      // Not lower. On a globe, below roughly this zoom MapLibre asks the GeoJSON source for no
      // tiles at all and it never loads, so the world turns with nothing drawn on it.
      zoom: 2,
      attributionControl: config.tileUrl ? { compact: true } : false,
    });
    try {
      await drawEstate(globe);
    } catch (error) {
      globe.remove();
      throw error;
    }
    map = globe;
    exporter.register(mapEl, () => captureMap(globe));
    fitToBands({ animate: false });
    message.hidden = true;
    apply();
  }

  /** @param {import('maplibre-gl').Map} globe */
  async function drawEstate(globe) {
    globe.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-left');

    // A tile that 404s is not fatal, so errors are reported rather than thrown.
    globe.on('error', function (event) {
      console.warn('netbox-spatial-lens map:', event?.error?.message || event);
    });

    /* The layers go on inside the `style.load` handler, not after awaiting it.
     *
     * The style here is an inline object rather than a URL, so `isStyleLoaded()` is already true
     * the instant the map is constructed; short-circuiting on it, or adding the layers in a
     * microtask chained off the event, both put `addSource` a beat too early. MapLibre accepts
     * the call, reports the source, and then never tiles it: the globe draws and the estate is
     * simply absent. */
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('the map style did not load')), ASSET_TIMEOUT);
      globe.once('style.load', function () {
        clearTimeout(timer);
        addLayers(globe);
        bindMapEvents(globe);
        resolve(undefined);
      });
    });

    /* The map is not accepted until the estate is actually on it.
     *
     * A globe that draws with no sites on it reads as "we have no sites" rather than as a map
     * that did not load, so that case ends in the failure message instead. It also fixes the
     * ordering: painting is `setFeatureState`, and calling that on a source whose worker has not
     * finished leaves the source stuck for good.
     *
     * Measured as "are there features on the map", not as `isSourceLoaded`, which has been seen
     * false on a source whose features were already drawn, and true on one that had tiled
     * nothing. */
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('the map drew no sites')), ASSET_TIMEOUT);
      const settle = () => {
        if (!globe.getLayer('sites') || !globe.querySourceFeatures('estate').length) return;
        clearTimeout(timer);
        globe.off('sourcedata', settle);
        globe.off('idle', settle);
        resolve(undefined);
      };
      globe.on('sourcedata', settle);
      globe.on('idle', settle);
      settle();
    });
  }

  /* The map as a canvas. Read inside the frame that draws it: the map keeps no copy of a frame
     once the browser has shown it. */
  /**
   * @param {import('maplibre-gl').Map} globe
   * @returns {Promise<import('lens/export').Capture>}
   */
  function captureMap(globe) {
    return new Promise(function (resolve) {
      globe.once('render', function () {
        const width = mapEl.clientWidth;
        const height = mapEl.clientHeight;
        const scale = exporter.SCALE;
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
        const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
        context.drawImage(globe.getCanvas(), 0, 0, canvas.width, canvas.height);
        const credit = document.createElement('span');
        credit.innerHTML = config.tileUrl ? config.attribution || '' : '';
        resolve({ canvas, width, height, credit: credit.textContent.trim() });
      });
      globe.triggerRepaint();
    });
  }

  if (!config.nodes.length) return;

  buildMap().catch(function (error) {
    // Dropped as well as removed: a live handle to a map nobody can see would be read by the
    // rest of this file as "the map is up" and called straight into.
    if (map) map.remove();
    map = null;
    message.textContent =
      error instanceof ReaderError
        ? error.message
        : 'The world map could not draw the estate. The browser console has the detail.';
    message.classList.add('is-error');
    message.hidden = false;
    if (!(error instanceof ReaderError)) console.warn('netbox-spatial-lens could not draw the map:', error);
  });
}

/**
 * The world page's drawing: the map.
 * @param {import('lens/page').SharedParts} parts
 */
export function startWorld(parts) {
  const mapEl = /** @type {HTMLElement | null} */ (document.querySelector('[data-lens-map]'));
  const config = readConfig('lens-map-config');
  if (mapEl && config) setupWorld(mapEl, config, parts);
}
