/*
 * The entry of the rack page: what it shares with the other levels, the column beside the
 * drawing, and the rack in 3D, set up in that order.
 */
import { readConfig } from 'lens/core';
import { setupExport } from 'lens/export';
import { setupFinders } from 'lens/finder';
import { setupLegends } from 'lens/legend';
import { setupRackPanel } from 'lens/rack_panel';
import { startRack3d } from 'lens/rack3d';
import { startViewState } from 'lens/state';

const state = startViewState();
const legend = setupLegends(state);
const finder = setupFinders(state);
const exporter = setupExport();
const panel = setupRackPanel(state);
const config = readConfig('lens-rack3d-config');
if (panel && config) startRack3d(config, { state, panel, legend, finder, exporter });
// Last, so the bands and ticks the link carries reach every listener above like a click.
legend.restore();
finder.restore();
