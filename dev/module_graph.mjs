// The plugin modules each module imports before it runs, for the preloads of a page, read with V8's own parser
// so that no form of import is missed.
import { readdirSync, readFileSync } from 'node:fs';
import { basename } from 'node:path';
import { SourceTextModule } from 'node:vm';

const SCRIPTS = new URL('../netbox_spatial_lens/static/netbox_spatial_lens/', import.meta.url);
const PLUGIN_MODULE = /^lens\/(\w+)$/;

/** @type {Record<string, string[]>} */
const graph = {};
const files = readdirSync(SCRIPTS).filter((name) => name.endsWith('.js'));
for (const file of files.sort()) {
  const source = readFileSync(new URL(file, SCRIPTS), 'utf8');
  const requests = new SourceTextModule(source, { identifier: file }).moduleRequests;
  graph[basename(file, '.js')] = requests.flatMap(({ specifier }) => PLUGIN_MODULE.exec(specifier)?.[1] ?? []);
}
process.stdout.write(`${JSON.stringify(graph, null, 2)}\n`);
