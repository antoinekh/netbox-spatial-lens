# AGENTS.md

netbox-spatial-lens is a NetBox plugin that draws the estate at three focal lengths (the world map, the floor plan, the rack in 3D) and recolours each drawing by a colouring: power, cooling, space, role and more. The scripts draw with Three.js and MapLibre.

## Find the architecture

- `docs/modules.md`: what each Python module and script holds. Read it before you add a module, a helper or an include: what you need may exist.
- `docs/gotchas.md`: NetBox, Three.js and drawing traps found the hard way. Read it before you touch power, cabling, depth, transparency or the dev stack.
- `docs/permissions.md`: what a drawing may show. Read it before you add a query.
- `docs/design.md`: how the views behave alike (hover cards, clicks, selection, links). Read it before you add something a reader hovers or clicks.
- `docs/extending.md`: the public interface for other plugins (`netbox_spatial_lens.extend`) and the floor layout REST API. A change there breaks someone else's code, so it needs an upgrade note.
- `docs/configuration.md`: every setting. A new setting gets its row there and its default in `__init__.py`.
- `docs/development.md`: the dev stack, the demo data, the tests, CI and the release steps.

## Rules

- Reuse first: a value, a conversion or a template fragment that two places need lives in one place, such as a helper in the module that owns it (`_mm()` in `floor_scene.py`) or an include in `templates/netbox_spatial_lens/inc/`.
- A drawing is built from querysets restricted to the reader: `.restrict(request.user, 'view')`, or `context.visible()` in a colouring.
- Performance is a feature: a hall of 80 racks or a rack of 150 cables draws without waiting. Data loads in bulk, one query per kind of object, and the query-count tests in `tests/` hold this. A change to what a drawing queries or sends says in the pull request what it costs.
- Python decides the geometry and the colours, and the scripts draw what the page config gives them, so every rule tests without a browser.
- A code comment says why, in one sentence.

## Scripts

- A page loads one ES module, its entry, with `{% lens_scripts '<entry>' %}`, which also writes the import map and preloads every module the entry reaches, from the `modules.json` that `make js-modules` writes. Modules import each other as `lens/<name>`, and every value they share is an import or an argument that the entry hands on.
- An entry only starts what other modules hold: it declares no function, and the floor, the rack and the world call `startPage(draw)` from `page.js`, which owns the setup order. No other module does anything when it is imported, so `tests/js/modules.test.mjs` imports each one in Node without a page. Run `make js-modules` after you change what a script imports, or CI fails.
- Every module types its exports, its parameters and its state in JSDoc, and reads a page config through the types `make js-contracts` writes from the schemas in `contracts/`; `make js-types` checks them.
- A value that may be null or undefined is checked, never cast to its type: an element or a data attribute the template always writes is read with `requiredElement`, `requiredData` or `requiredNumber` from `core.js`, which throw an error that names what is missing, and a part that a page may lack is found by its caller and passed in.
- Modules talk through what the entry hands on (a part's methods, such as `plan.onSearch`), the typed `lens:filter` and `lens:finder` events (`types/globals.d.ts`), and classes. A class that one module writes and another reads is a named constant its one writer exports (`FILTERED` in `legend.js`, `UNFOCUSED` in `finder.js`); never spell it twice.
- A drawn object is a kind in `kinds.js`: the template marks its element with `data-lens-kind`, and the plan, the editor, the zoom and the 3D room find it, match it and build its hover card through its kind. A kind has one typed item: the plan reads it from the element, a 3D drawing makes it with the kind's adapter from its scene, and a card is never built from anything else.
- In 3D, many small objects are one mesh grouped by material (`batch.js`) and many small pictures one texture (`atlas.js`). A side of a box is named with `BOX_SIDE` (`stage3d.js`), never by its index, and `tests/js/box.test.mjs` holds those names to Three.js's `BoxGeometry`. `test_browser_budgets.py` holds the shader programs, the texels and the draw calls; a change that needs more raises the budget in the same pull request and says why.

## Explicit state

Every field, flag or variable that moves through states is a state machine, in Python and in the scripts alike, and it is written explicitly:

- Name its states: an `Enum`, or a NetBox `ChoiceSet` for a stored value, in Python; a frozen object of names in a script. Code compares against those names.
- Give it one owner that every writer calls (views, the REST API, forms, signals, jobs, event handlers); the value is read-only everywhere else.
- Each transition checks a guard on the current state, then writes and announces once. A stored state also locks its row first.
- Ask for a target state, never a toggle, so a double click or a stale page cannot undo it.
- Give every state an exit. Refuse impossible combinations of fields in `clean()`, and repair old rows with a migration.
- Keep each state rule in one function.

## Tests

Write the test first and see it fail: a test earns its place by going red without the change. `make test` runs the suite in the dev stack, and `make lint` runs ruff as CI does. Check a visual change in a browser too, and say in the pull request what you looked at.

A change to the scripts passes, as CI does: `make js-lint`, `make js-types`, `make js-contracts-check`, `make js-modules-check`, `make test-js` and `make test-browser`. Run `npm ci` first: the browser tests serve Three.js and MapLibre from `node_modules`, at the releases the default `three_base`, `map_js` and `map_css` load, and `tests/test_pins.py` fails when the two differ, so a change of one of those defaults changes `package.json` in the same pull request.

## Pull requests

- The title and the commits follow Conventional Commits, in lowercase: `fix(floor): ...`. The type of the title gives the section of the changelog line: `feat` Added, `fix` Fixed, `perf` Performance, any other type Changed.
- A pull request from a fork leaves `CHANGELOG.md` to the maintainer, who writes its line at merge from the title.
- A change of default behaviour gets an upgrade note that says how to get the old behaviour back.
- When a pull request depends on another, the description says which one goes in first.
