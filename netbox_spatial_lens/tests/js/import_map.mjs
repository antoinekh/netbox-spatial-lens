// Resolves `lens/<name>` as a page's import map does, so a module that imports another runs in Node as it is served.
import { registerHooks } from 'node:module';

const SCRIPTS = new URL('../../static/netbox_spatial_lens/', import.meta.url);

registerHooks({
  resolve(specifier, context, nextResolve) {
    const module = /^lens\/(\w+)$/.exec(specifier);
    return nextResolve(module ? new URL(`${module[1]}.js`, SCRIPTS).href : specifier, context);
  },
});
