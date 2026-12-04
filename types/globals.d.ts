// The objects the classic scripts share through window, loosely typed because each one is a plain object of functions.
interface Window {
  lensState: any;
  lensExport: any;
  lensFloor: any;
  lensFinder: any;
  lensLegendFilter: any;
  lensRackPanel: any;
  lensEditor: any;
}

// Every element the scripts query is an HTML or an SVG element, and both carry data attributes.
interface Element {
  readonly dataset: DOMStringMap;
}

// MapLibre is loaded from `map_js` as a classic script, at the version the `maplibre-gl` dev dependency pins.
declare const maplibregl: typeof import('maplibre-gl');
interface Window {
  maplibregl: typeof import('maplibre-gl');
}

// What a legend tells the page when the reader picks or clears a band.
interface LensFilterDetail {
  group: string;
  bands: string[];
  label: string;
  count: number;
}

// What a finder tells the page when the reader ticks or clears a row.
interface LensFinderDetail {
  group: string;
  picked: string[];
}

interface DocumentEventMap {
  'lens:filter': CustomEvent<LensFilterDetail>;
  'lens:finder': CustomEvent<LensFinderDetail>;
}
