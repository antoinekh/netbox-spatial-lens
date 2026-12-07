# netbox-spatial-lens development stack.
#
# Its own Compose project, database and ports, so it runs beside the netbox-change-control
# stacks without disturbing them. Run every target from the repository root.

COMPOSE_PROJECT := netbox-spatial-lens
NETBOX_DOCKER   := ../netbox-docker
DEMO_SQL        := ../netbox-demo-data/sql/netbox-demo-v4.7.sql
# Start the stack with netbox-branching alongside the plugin: `make up BRANCHING=true`.
BRANCHING       ?= false
# Start the stack with the colourings from docs/extending.md registered: `make up EXAMPLES=true`.
EXAMPLES        ?= false
# The one place of the Playwright version: the Python client, the `browser` service's server and CI read it here.
PLAYWRIGHT := 1.65.2
RUN := cd $(NETBOX_DOCKER) && NETBOX_BRANCHING=$(BRANCHING) LENS_EXAMPLES=$(EXAMPLES) PLAYWRIGHT=$(PLAYWRIGHT) docker compose -p $(COMPOSE_PROJECT) -f docker-compose.yml -f ../netbox-spatial-lens/dev/docker-compose.yml
EXEC := $(RUN) exec -T netbox /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py
# Pinned so a new release cannot fail an unrelated pull request; CI runs `make lint`. Override
# with RUFF=ruff if you have it installed.
RUFF    ?= uvx ruff@0.17.6
# The checks for the scripts are development tools only: `npm ci` installs them, pinned by the lockfile.
NODE_BIN := node_modules/.bin
# The schemas of the JSON the pages hand the scripts; common.json only holds shapes the others share.
CONTRACTS := netbox_spatial_lens/contracts
SCHEMAS = $(filter-out %/common.json,$(wildcard $(CONTRACTS)/*.json))
JSON2TS = $(NODE_BIN)/json2ts --cwd $(CONTRACTS) --bannerComment '/* Written by make js-contracts from $(CONTRACTS)/: change the schema, then run it. */'
# What each script imports, read by the server to preload a page's modules.
MODULES := netbox_spatial_lens/modules.json
SOURCES := netbox_spatial_lens dev/lens_examples dev/configuration testing .github/scripts

.DEFAULT_GOAL := help

.PHONY: help
help:  ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

.PHONY: up
up:  ## Start the stack with the plugin mounted
	$(RUN) up -d

.PHONY: down
down:  ## Stop the stack
	$(RUN) down

.PHONY: reload
reload:  ## Restart NetBox and the worker to pick up source changes
	$(RUN) restart netbox netbox-worker

.PHONY: migrations
migrations:  ## Generate migrations for the plugin
	$(RUN) exec -T --user $(shell id -u):$(shell id -g) netbox \
	  /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py makemigrations netbox_spatial_lens

.PHONY: migrate
migrate:  ## Apply the plugin migrations
	$(EXEC) migrate netbox_spatial_lens

.PHONY: demo-data
demo-data:  ## Drop the database and load the NetBox demo data, then migrate
	@echo "This destroys the $(COMPOSE_PROJECT) database."
	$(RUN) stop netbox netbox-worker
	docker cp $(DEMO_SQL) $$($(RUN) ps -q postgres):/tmp/demo.sql
	$(RUN) exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d postgres -q -c "DROP DATABASE IF EXISTS netbox;"'
	$(RUN) exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d postgres -q -c "CREATE DATABASE netbox OWNER \"$$POSTGRES_USER\";"'
	@# The dump assigns the public schema to a "postgres" role this cluster does not have, and
	@# its header empties search_path, which leaves the ltree operators in the trigger WHEN
	@# clauses unresolvable. Both lines are rewritten before loading.
	$(RUN) exec -T postgres sh -c 'sed -e "s/^ALTER SCHEMA public OWNER TO postgres;/ALTER SCHEMA public OWNER TO \"$$POSTGRES_USER\";/" -e "s/^SELECT pg_catalog.set_config(.search_path., .., false);/SELECT pg_catalog.set_config('"'"'search_path'"'"', '"'"'public'"'"', false);/" /tmp/demo.sql > /tmp/demo-fixed.sql'
	$(RUN) exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d netbox -q -v ON_ERROR_STOP=1 -f /tmp/demo-fixed.sql'
	$(RUN) start netbox
	@echo "Waiting for NetBox to migrate the plugin tables in..."
	$(RUN) up -d --wait netbox netbox-worker

.PHONY: static
static:  ## Collect the plugin's CSS and JS into NetBox's static directory
	@# Runs as root: the static directory is owned by root in the image, and a plugin mounted
	@# on PYTHONPATH rather than pip-installed is not collected by the entrypoint.
	$(RUN) exec -T --user root netbox /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py collectstatic --no-input

.PHONY: enrich
enrich:  ## Fill in the fields the demo data leaves blank, so the views have something to draw
	$(EXEC) lens_enrich --all

.PHONY: autoplace
autoplace:  ## Create a floor per site and lay its racks out in rows
	$(EXEC) lens_autoplace

.PHONY: examples
examples:  ## Fill in the custom fields the extending examples colour by (needs `make up EXAMPLES=true`)
	$(EXEC) lens_examples_data

.PHONY: test
test:  ## Run the plugin test suite inside the container, without the browser tests
	$(EXEC) test netbox_spatial_lens --keepdb -v 2 --exclude-tag browser

.PHONY: playwright-version
playwright-version:  ## Print the Playwright version the browser tests use
	@echo $(PLAYWRIGHT)

.PHONY: test-browser
test-browser:  ## Run the browser tests in Chromium (starts the browser service, installs the Playwright client)
	@# Recreated on every run: it lives in the netbox container's network, which goes with that container.
	$(RUN) --profile browser up -d --force-recreate browser
	@# The client's own Node driver needs libatomic, which the NetBox image leaves out; both go
	@# when the container is recreated, so they are checked on every run.
	$(RUN) exec -T -u root netbox sh -c 'ldconfig -p | grep -q libatomic.so.1 \
	  || (apt-get update -qq && apt-get install -y -qq --no-install-recommends libatomic1 >/dev/null)'
	$(RUN) exec -T -u root netbox sh -c '/opt/netbox/venv/bin/python -c "import playwright" 2>/dev/null \
	  || uv pip install --quiet --python /opt/netbox/venv/bin/python playwright==$(PLAYWRIGHT)'
	$(RUN) exec -T -e LENS_BROWSER_WS=ws://localhost:3000/ netbox \
	  /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py test netbox_spatial_lens --keepdb -v 2 --tag browser $(ARGS)

.PHONY: test-js
test-js:  ## Run the script tests with Node's own test runner, as CI does
	node --import ./netbox_spatial_lens/tests/js/import_map.mjs --test --test-timeout=30000 'netbox_spatial_lens/tests/js/*.test.mjs'

.PHONY: js-lint
js-lint:  ## Lint the scripts and check their format with Biome, as CI does (needs `npm ci`)
	$(NODE_BIN)/biome ci .

.PHONY: js-format
js-format:  ## Format the scripts and apply Biome's safe fixes
	$(NODE_BIN)/biome check --write .

.PHONY: js-types
js-types:  ## Type-check the scripts with tsc, as CI does (needs `npm ci`)
	$(NODE_BIN)/tsc -p jsconfig.json

.PHONY: js-contracts
js-contracts:  ## Write types/contracts/ from the schemas of what the pages hand the scripts
	mkdir -p types/contracts
	for schema in $(SCHEMAS); do \
	  $(JSON2TS) -i $$schema -o types/contracts/$$(basename $$schema .json).d.ts || exit 1; \
	done

.PHONY: js-modules
js-modules:  ## Write modules.json, the plugin modules each script imports, which the pages preload
	node --experimental-vm-modules --no-warnings dev/module_graph.mjs > $(MODULES)

.PHONY: js-modules-check
js-modules-check:  ## Fail when modules.json is not what the scripts import, as CI does
	@node --experimental-vm-modules --no-warnings dev/module_graph.mjs | diff -q - $(MODULES) >/dev/null \
	  || { echo "$(MODULES) is out of date: run make js-modules"; exit 1; }

.PHONY: js-contracts-check
js-contracts-check:  ## Fail when types/contracts/ is not what the schemas make, as CI does
	@for schema in $(SCHEMAS); do \
	  $(JSON2TS) -i $$schema | diff -q - types/contracts/$$(basename $$schema .json).d.ts >/dev/null \
	    || { echo "types/contracts/ is out of date for $$schema: run make js-contracts"; exit 1; }; \
	done
	@for types in types/contracts/*.d.ts; do \
	  test -f $(CONTRACTS)/$$(basename $$types .d.ts).json || { echo "$$types has no schema: delete it"; exit 1; }; \
	done

.PHONY: shell
shell:  ## Django shell
	$(RUN) exec netbox /opt/netbox/venv/bin/python /opt/netbox/netbox/manage.py shell

.PHONY: logs
logs:  ## Follow the NetBox log
	$(RUN) logs -f netbox

.PHONY: check
check:  ## Django system checks
	$(EXEC) check

.PHONY: lint
lint:  ## Lint the sources, the same way CI does
	$(RUFF) check $(SOURCES)
	$(RUFF) format --diff $(SOURCES)

.PHONY: format
format:  ## Apply ruff fixes
	$(RUFF) check --fix $(SOURCES)
	$(RUFF) format $(SOURCES)
