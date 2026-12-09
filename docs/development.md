# Development

The dev stack, the demo database, and the two commands that fill it. None of this is needed to run the plugin: it exists so there is something to look at while working on it.

## The stack

It runs on [netbox-docker](https://github.com/netbox-community/netbox-docker), in its own Compose project, on its own port, so it does not disturb another NetBox stack on the same machine. `dev/` holds the whole of it: a Compose override and one config file. Two sibling checkouts are expected beside this one:

```text
netbox/
├── netbox-spatial-lens/  this repository
├── netbox-docker/        the stack it runs on
└── netbox-demo-data/     the database it is tested against
```

```bash
make up          # start the stack (NetBox 4.7 on http://localhost:8890)
make demo-data   # drop the database and load netbox-demo-data, then migrate
make static      # collect the plugin's CSS and JS
make enrich      # fill in the fields the demo data leaves blank
make autoplace   # create a floor per site and lay its racks out in rows
make enrich      # again, to draw a plan under each floor autoplace created
make test        # run the test suite
```

The override mounts only `dev/configuration/plugins.py` over netbox-docker's own config directory, so `configuration.py`, `extra.py` and `logging.py` stay netbox-docker's and cannot drift from it.

Sign in as `admin` / `admin`. `make help` lists the rest: `reload`, `migrations`, `shell`, `logs`, `lint`, `format`.

Two of these are easy to forget. **A plugin on `PYTHONPATH` is not collected by the entrypoint**, so run `make static` after touching anything under `static/`. And a template change needs `make reload`, not `make static`. [docs/gotchas.md](gotchas.md) has the rest.

## Filling the demo database

netbox-demo-data is an inventory, not a floor plan. It records no rack footprints, no coordinates, no cooling, and most of its racks are empty, so the views have almost nothing to draw. Two commands close that gap.

### `lens_enrich`

Fills in the fields this plugin draws with, and **never overwrites a value that is already there**. Run with no flags it does everything; each flag does one part.

| Flag | Fills in |
|---|---|
| `--racks` | Rack footprints, cooling and airflow |
| `--geo` | Site latitude and longitude, so the world map has points |
| `--fill` | Mounts devices in racks that stand empty |
| `--cable` | Cables and powers the devices `--fill` mounted |
| `--circuits` | Circuits between sites, so the map has links |
| `--europe` | European sites and transatlantic circuits, for a worldwide map |
| `--uplinks` | A cable from each rack's top-of-rack switch to a pair of spines in other racks |
| `--plans` | A schematic architect drawing under each floor, so the background-layer feature has something to show |
| `--all` | Everything above, the same as no flag |
| `--seed` | The random seed, so a run repeats (default: `1`) |

`--plans` draws only under floors that already exist, so run the command again after `lens_autoplace` creates them.

### `lens_autoplace`

Creates a floor per site and lays its unplaced racks out in rows.

> [!CAUTION]
> This is a bootstrap aid for a demo or development database. **Do not run it against a production NetBox.** It invents a room that does not exist: racks in tidy rows, a room sized to fit them, and no relationship to the building. A floor plan whose whole value is that it matches the real room is worth nothing when it was generated, and once the racks are placed nobody can tell which positions were measured and which were guessed. Draw the real room instead: the README's [Your first floor](../README.md#your-first-floor) is three steps.

It never moves a rack somebody has already placed, unless you pass `--replace`.

```bash
# Every site with racks, one floor each.
manage.py lens_autoplace

# One site, in a room of a stated size.
manage.py lens_autoplace ncsu-065 --width 40 --depth 25

# One floor per location rather than one per site, which is the shape a site
# with named rows or halls actually has.
manage.py lens_autoplace ncsu-065 --per-location
```

In the demo data, `MDF` is the site worth looking at: 26 racks, of which 24 are in three rows of eight. With `--per-location` it becomes four rooms, which is what the site page is for.

## The extending examples

`make up EXAMPLES=true` starts the stack with `dev/lens_examples`, a plugin whose `spatial_lens` module is the example of [extending.md](extending.md), read from the page: **Heat** and **Failed** on the floor, **Support** in the rack view and **Tier** on the world map. It also offers the demo's `compliancy` custom field as a filter. Without the flag, the stack shows only what the plugin ships.

```bash
make up EXAMPLES=true   # the stack, with the examples registered
make static             # again: recreating the containers drops the collected files
make examples           # create heat_load_kw, support_end and service_tier, and fill them in
```

`make examples` never overwrites a value, and takes the same seed each run. `make test` runs inside the running stack, so with the examples on, the suite also sees their colourings.

## Branching

The dev stack leaves [netbox-branching](https://github.com/netboxlabs/netbox-branching) out by default. `make up BRANCHING=true` mounts a sibling `netbox-branching` checkout and enables it, and `make test` then also runs `tests/test_branching.py`, which is skipped without it.

## Tests

```bash
make test        # the whole suite, inside the container, without the browser tests
make test-browser  # the browser tests, in Chromium (make test-browser ARGS="-k floor" for some)
make test-js     # the script tests, with Node's own test runner (Node 22 or later)
make lint        # ruff check and format --diff, as CI does
make format      # apply ruff fixes
make js-lint     # Biome: lint the scripts and check their format, as CI does
make js-types    # tsc: type-check the scripts from their JSDoc types, as CI does
make js-format   # apply Biome's format and safe fixes
make js-contracts        # write types/contracts/ from the contract schemas
make js-contracts-check  # fail when types/contracts/ is out of date, as CI does
make js-modules          # write modules.json, the plugin modules each script imports
make js-modules-check    # fail when modules.json is out of date, as CI does
```

A rule that lives only in a script, such as what `state.js` carries on a link, is tested in `tests/js/` against a stand-in page, without a browser; `box.test.mjs` also reads the npm copy of Three.js (`npm ci`), to hold the layout of its `BoxGeometry` that the 3D drawings take sides from. `make test-js` loads `tests/js/import_map.mjs` first, which resolves `lens/<name>` as a page's import map does, so a module that imports another runs in Node as it is served.

The scripts are served as they are written: there is no build step, and nobody needs Node to install or change the plugin. Node is only a tool for the checks. `npm ci` installs Biome, TypeScript, the Three.js and MapLibre types and the schema tools at the versions `package-lock.json` pins; `@types/three` and `maplibre-gl` follow the versions the `three_base` and `map_js` defaults load, so change them together.

The JSON the pages and the API hand the scripts is a contract written once, as JSON Schemas in `contracts/`: the six page configs (`lens-floor3d-config`, `lens-rack3d-config`, `lens-map-config`, `lens-editor-config`, `lens-rack-config`, `lens-layer-upload-config`), the answer of `floors/<id>/devices/` and the trace. `tests/test_contracts.py` checks what Python sends against them, for a superuser and for a reader who may see only part of the estate; `make js-contracts` turns them into `types/contracts/`, which the scripts read their configs with, so `make js-types` fails when a script reads a field Python does not send. Change a config in three places: the Python that builds it, its schema, then `make js-contracts`.

TypeScript checks the plain JavaScript through `jsconfig.json`, whose `paths` mirror the page's import map and which refuses a parameter or a variable whose type it cannot tell (`noImplicitAny`) a caught value read as an `Error` without a check (`useUnknownInCatchVariables`), and a value that may be null or undefined used without a check (`strictNullChecks`). An element or a data attribute the template always writes is read with `requiredElement` or `requiredData` and `requiredNumber` (`core.js`), which name what is missing, rather than cast; `types/globals.d.ts` declares MapLibre, which loads as a classic script, and the details of the `lens:filter` and `lens:finder` events. A page preloads the modules its entry imports from `modules.json`, which `make js-modules` writes with V8's own parser (`dev/module_graph.mjs`): run it after you change what a script imports. `tests/test_import_map.py` checks that every page maps every module at a versioned URL and preloads exactly the modules its entry imports.

A script that throws leaves a page that renders on the server and stays blank in the browser, so the tests tagged `browser` open the pages in Chromium: `BrowserTestCase` in `tests/base.py` runs Django's live server, logs a page in, keeps every console error, waits for a JavaScript condition (`wait_for`) and counts the WebGL shader programs, the texels sent to the GPU and the draw calls of the last frame (`webgl_counts`). `make test-browser` starts the dev stack's `browser` service, a Playwright server that shares the netbox container's network so each reaches the other at `localhost`, installs the Playwright client in the container (and `libatomic1`, which its Node driver needs and the NetBox image leaves out), then runs those tests; the Playwright version is `PLAYWRIGHT` in the Makefile, which the `browser` service in `dev/docker-compose.yml` and the CI step read (`make playwright-version`). A page loads Three.js and MapLibre from their CDN, and the tests serve those URLs from `node_modules` instead (`serve_local_copies`), so an outage there cannot fail a run: run `npm ci` first. `tests/test_pins.py` holds the npm copies to the releases the settings load by default. CI runs them in one more job of the test matrix, which installs the npm copies and Chromium on the runner. That job runs beside the others, so a pull request waits no longer for it: on 2026-12-05 it took 357 s against 413 s for the slowest suite job, 20 s of which installs Playwright and Chromium.

What they cover: every page with a drawing opens with no console error, including with 3D turned off (`test_browser_pages.py`); what a link, a colouring switch, a reload, the way back and a new tab keep of the view (`test_browser_state.py`); the layout editor from placing a rack to what Save writes (`test_browser_editor.py`); and the 3D budgets (`test_browser_budgets.py`). The budgets count, on `budget_floor` (20 racks of 20 devices), the shader programs made, the texels of the textures sent to the GPU and the draw calls of a frame, for the Cabinets and Devices views: counts are the same on CI's software renderer as on a real GPU, where a time would not be. A change that needs more raises the budget in the same pull request and says why.

The suite reuses its database between runs. A test that changes a migration needs it dropped: `make demo-data`.

Every behaviour here is meant to be covered by a test rather than by a paragraph. [Permissions](permissions.md) says which tests cover the permission rules, and the query-count tests in `tests/test_elevation.py` are the guard against a drawing quietly becoming one query per object.

## Code review

Greptile reviews each pull request when it opens and after each push. Its configuration is in `.greptile/`: `config.json` sets what it comments on, and `files.json` gives it the pages of `docs/` and `COMPATIBILITY.md` as context. Comment `@greptileai` on a pull request to ask for a new review.

## CI and releases

Three GitHub Actions workflows live in `.github/workflows/`:

| Workflow | Runs on | Does |
|---|---|---|
| `lint.yaml` | every pull request and push to `master` | `make lint`: `ruff check` and `ruff format --diff` |
| `tests.yaml` | every pull request and push to `master` | the suite on NetBox 4.7.0 with Python 3.12, 3.13 and 3.14, once more on 3.12 with netbox-branching, on the latest NetBox 4.7 release (4.7.7) with Python 3.14, and the browser tests in Chromium on 3.12, against PostgreSQL 17 and Redis 7; also fails on a missing migration; and, on Node 24, `make js-lint`, `make js-contracts-check`, `make js-modules-check`, `make js-types` and `make test-js` |
| `release.yaml` | a published GitHub release, or by hand | builds the wheel and sdist, runs `twine check`, and publishes to PyPI; a manual run only builds and checks |

The tests job configures NetBox with `testing/configuration.py`. `LENS_BRANCHING=true` adds netbox-branching to it.

Every workflow installs with [uv](https://github.com/astral-sh/uv).

To release:

1. Set `version` in `pyproject.toml`, move the `## Unreleased` block of `CHANGELOG.md` under a new version heading, and add the release to `COMPATIBILITY.md`.
2. Commit, then tag `vX.Y.Z` with the same version and push the tag.
3. Publish a GitHub release on that tag. `release.yaml` refuses a tag that does not match `pyproject.toml`.

PyPI shows `README.md` as the project page and cannot follow its relative links, so the release job runs `.github/scripts/pypi_readme.py` before the build: the captures and the links to `docs/` point at the release tag on GitHub. The README in the repository keeps its relative links.

Publishing uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): PyPI checks the workflow's identity, and no API token is stored in the repository.
