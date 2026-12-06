/*
 * What every level of the estate starts alike, in the order it needs: the view state a link carries,
 * the legends, the finders and the export, then the page's own drawing, then what the link asked for.
 */
import { setupExport } from 'lens/export';
import { setupFinders } from 'lens/finder';
import { setupLegends } from 'lens/legend';
import { startViewState } from 'lens/state';

/**
 * What a level's drawing is handed.
 * @typedef {object} SharedParts
 * @property {import('lens/state').ViewState} state
 * @property {import('lens/legend').Legends} legend
 * @property {import('lens/finder').Finders} finder
 * @property {import('lens/export').Exporter} exporter
 */

/**
 * Start what every level shares, then `draw` with it.
 * @param {(parts: SharedParts) => void} draw
 */
export function startPage(draw) {
  const state = startViewState();
  const parts = { state, legend: setupLegends(state), finder: setupFinders(state), exporter: setupExport() };
  draw(parts);
  // Last, so the bands and ticks the link carries reach every listener the drawing set up, like a click.
  parts.legend.restore();
  parts.finder.restore();
}
