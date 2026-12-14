# Changelog

## Unreleased

### Added

- **NetBox 4.8:** the plugin runs on NetBox 4.8 as well as 4.7.
- **Security:** the plugin's scripts carry the page's nonce, so every page draws under a Content Security Policy set with NetBox 4.8's `SECURE_CSP`; `docs/configuration.md` gives a policy for the default settings.
- **Site page:** with the new `floor_level_field` setting, which names a decimal custom field on Location, the floors are filed by building and storey, from the top storey down. ([#11](https://github.com/antoinekh/netbox-spatial-lens/pull/11) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Locations:** every location has a Spatial Lens tab with the floors in it and under it, and the floor, layout editor, rack and location pages name the locations on the way up. ([#11](https://github.com/antoinekh/netbox-spatial-lens/pull/11) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Site page:** the thumbnail of a floor with no racks shows its background layers. ([#11](https://github.com/antoinekh/netbox-spatial-lens/pull/11) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Floor:** a location can be drawn on a floor as an area, in 2D and 3D, from the new Location placements menu or the REST API; a click on an area opens the location's floor or its tab, and a floor with no racks opens on its 2D plan. ([#12](https://github.com/antoinekh/netbox-spatial-lens/pull/12) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Floor:** an area's name is drawn inside it where it fits, on several lines if needed, else beside it on a leader. ([#21](https://github.com/antoinekh/netbox-spatial-lens/pull/21) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Layout editor:** a new Locations panel offers the next level down, such as the buildings of a site or the storeys of a building; pick one, click the plan to put it down, then move it, drag its corners, add or remove corners and take it off, saved and undone with the racks. ([#22](https://github.com/antoinekh/netbox-spatial-lens/pull/22) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **REST API:** the floor layout sends the areas drawn on the floor, with their outline, colour, legend band, hover card facts, link and name position, and says whether the colouring colours the racks or the areas.
- **Floor:** the areas of a floor are coloured by the new location colourings, space, power, status or tenant, filled on a plan with no racks and outlined among racks; another plugin can add its own at `Level.LOCATIONS`. ([#13](https://github.com/antoinekh/netbox-spatial-lens/pull/13) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **IP space (beta):** a heat map of IPv4 and IPv6 address space, one VRF at a time, where each prefix and free block sits at its real place and size. It is off until the new `beta_features` setting names `ipam-heatmap`.

### Changed

- **Docs:** a new page, `docs/buildings.md`, shows with four captures how to file a site by building and storey, put the locations on the plans and read their colourings.
- **CI:** the suite also runs on NetBox 4.7.7, the latest 4.7 release.
- **CI:** the suite runs on NetBox 4.8 with Python 3.12 and 3.14, and the browser tests run on 4.7 and 4.8.
- **Development:** the dev stack runs on port 8900 and serves the CSS and JS from the source, so `make static` is gone; `make test` takes `ARGS`.

### Performance

- **Site page:** the floor thumbnails leave out the data that only a script reads, so a site of 248 racks sends 606 kB instead of 790 kB (30 kB instead of 38 kB compressed) and renders in 255 ms instead of 283 ms.

### Fixed

- **Floor and layout editor:** a hovered zoom button stays readable, as the 3D and 2D buttons do, instead of going white on white. ([#20](https://github.com/antoinekh/netbox-spatial-lens/pull/20) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Floor:** an area whose location moved to another building or site, or whose floor was bound to another location, is no longer drawn there, in the editor or on the site page, and comes back if the move is undone.
- **Floor:** an area outline that crosses itself, repeats a corner or has all its corners on one line is refused, as it could not be seen or clicked.
- **Layout editor:** a save that NetBox refuses says why on the status line when one change fails, and in the console, instead of a status code.
- **Floor, layout editor and REST API:** a background layer the reader may not view is no longer drawn, listed or sent, as on the site page.
- **REST API:** the floor layout chooses its colouring as the floor page does: a default with no data gives way to the first colouring that has some, and `gave_way` names it; ask for `colour=power` to keep Power.
- **Site page:** when no rack on the page has data for the default colouring, the page opens on the first colouring that has some and says so, as a floor does. ([#24](https://github.com/antoinekh/netbox-spatial-lens/pull/24) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))

## v0.8.0 (2026-12-07)

### Changed

- **Extending:** `Level` is a `StrEnum`, so `str(Level.RACKS)` and `f'{Level.RACKS}'` give `racks`, not `Level.RACKS`. A comparison with `'racks'` is unchanged.
- **Extending:** the support example reads today's date in NetBox's time zone (`timezone.localdate()`).
- **CI:** lints with ruff 0.17.6 through `make lint`, which also checks `dev/`, `testing/` and `.github/scripts/`.
- **CI:** ruff checks more rules: Django, timezone-aware datetimes and logging.
- **CI:** the script tests run with Node's own test runner, through `make test-js`, and check that every module imports without a page.
- **CI:** the scripts are linted and format-checked with Biome and type-checked from their JSDoc types with TypeScript, which refuses a value with no type and a value that may be null used without a check, through `make js-lint` and `make js-types`.
- **CI:** the JSON the pages and the API hand the scripts is checked against JSON Schemas, in the Python tests and, through types generated from the same schemas, in the scripts.
- **CI:** every page with a drawing is opened in Chromium, which fails on a console error; `make test-browser` runs these tests against the dev stack.
- **CI:** browser tests also hold what a link, a colouring switch, a reload and the way back keep of the view, the layout editor down to what Save writes, and the shader programs, texture sizes and draw calls of a 3D floor of 400 devices.
- **Internal:** the scripts are ES modules around one shared core, with one entry per page, whose imports the page preloads, and no globals.
- **Internal:** every object a drawing shows is a kind in one place (`kinds.js`), which gives its hover card, what the find box matches and what it joins.

### Performance

- **Floor 3D:** the Devices view of 80 racks and 2,237 devices is ready in 0.8 s instead of 7.3 s, with 1,247 draw calls a frame instead of 7,293; the Cabinets view draws 422 instead of 1,222. The devices show at once, and their images as they arrive.

### Fixed

- **Rack view and floor:** another colouring picked from the toolbar keeps the Colour face, the 2D view, the names, the find box, the ticked rows and the picked cable bands, in a new tab too. ([#10](https://github.com/antoinekh/netbox-spatial-lens/pull/10) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Floor and rack view:** another colouring, a reload or a copied link keeps the 3D camera and the zoom of the 2D plan. ([#14](https://github.com/antoinekh/netbox-spatial-lens/pull/14) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **World map:** another site or circuit colouring keeps the ticked rows and the bands of the other legend.
- **Rack view:** Names shows the device names in Colour mode too.
- **Layout editor:** the "Not yet placed" panel no longer says that every rack is placed while it lists a removed rack.
- **Find boxes and editor fields:** each field has a name, so Chrome no longer reports a form field with no id or name.
- **Rack view:** a search for "None" in the cabling list no longer finds every cable that stays inside the rack.
- **Layout editor:** the position and the status stand on a line of their own under the toolbar, so the plan no longer moves under the pointer when they appear. ([#18](https://github.com/antoinekh/netbox-spatial-lens/pull/18) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **Floor and layout editor:** the zoom buttons stand in a strip of their own beside the 2D plan, so they no longer cover a rack or a wall in its bottom-right corner. ([#17](https://github.com/antoinekh/netbox-spatial-lens/pull/17) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **3D views:** the camera stops where the pointer lets go, and a turn of the camera no longer draws the shadow again: about 480 draws less per frame on a floor of 80 racks. ([#16](https://github.com/antoinekh/netbox-spatial-lens/pull/16) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))
- **REST API:** a background layer uploaded as a form without `enabled` is drawn, as one sent as JSON is. ([#19](https://github.com/antoinekh/netbox-spatial-lens/pull/19) by [@SRF-kaulpa](https://github.com/SRF-kaulpa))

## v0.7.0 (2026-11-30)

### Upgrade notes

- **Rack view cabling.** The network, console and outlet cables of a device whose role contains `switch`, `router`, `firewall`, `spine` or `leaf` now leave from its front. Set `front_cabled_roles` to `[]` to draw every cable from the back of the rack, as before.

### Added

- **Rack view:** a cable leaves its device from the face its port is on. Front ports are at the front, rear ports and power inlets at the rear, and for the other ports the role of the device decides: the new `front_cabled_roles` setting lists the words that mark a role as cabled at the front (switches, routers, firewalls, spines and leaves by default). Cables at the front are laced in front of the front rail. ([#7](https://github.com/antoinekh/netbox-spatial-lens/pull/7) by [@cbeye-netbox](https://github.com/cbeye-netbox))
- **Rack view:** the Port allocation header of a selected device has an "Open the device" link after its name, as a selected circuit's card has "Open the circuit" on the world map. A double click still opens it.
- **3D floor:** the background layers of a floor are drawn on the 3D floor too, under the grid, at the place, size, rotation and opacity the plan gives them. ([#5](https://github.com/antoinekh/netbox-spatial-lens/pull/5) by [@cbeye-netbox](https://github.com/cbeye-netbox))

### Changed

- **Code review:** Greptile reviews the pull requests, with its configuration in `.greptile/`.
- **Internal:** the layout editor decides in one function what a move, a removal, a placement or a save makes of a rack's pending change (create, update or delete).
- **Status lines:** on the world map the line says what the picked bands leave and what the selection reaches together, where the last one written used to replace the other. In the layout editor, "Saved" or a failed save stays until the next edit instead of going at the next click.
- **Internal:** the rack's Images and Colour modes are named once, and each device reads the rack's mode when it paints instead of keeping its own copy.
- **Internal:** the selection on the world map has one writer, and the card of a selected circuit is drawn from it instead of holding a copy.
- **CI:** every workflow installs with uv in place of pip.
- **CI:** a pull request or a push that changes only the documentation runs no test suite. A change to `docs/extending.md` still runs it, because a test runs the example on that page.
- **Selection:** on the world map and in the rack view, a click on the object already selected keeps it selected. It cleared the selection before, so a double click that opens a device in a new tab left the rack with nothing selected. A click on an empty spot, a click outside the drawing or Escape clears the selection.
- **Hover cards:** in the 3D floor and the rack view, the card ends with what a click does, as on the world map and the floor plan: look inside a rack, select a device or a reservation, trace a cable.
- **Rack view:** the link of a selected reservation reads "Open the reservation", like "Open the circuit" on the world map, and it has the colour of a link instead of the grey of the text around it.
- **Contributing:** `AGENTS.md` gives the conventions of the code and of a pull request, to people and to coding agents, and Greptile reviews against it. `docs/design.md` gives how the views behave alike: hover cards, clicks, selection and links.

### Fixed

- **3D floor:** the shadow of a cabinet no longer changes while the camera moves. The shadow plane lay at the height of the slab, and which of the two was drawn in front changed from frame to frame. ([#4](https://github.com/antoinekh/netbox-spatial-lens/pull/4) by [@cbeye-netbox](https://github.com/cbeye-netbox))
- **3D drawings:** a touch that the browser turns into a scroll or a zoom no longer stops the hover cards until the next tap.
- **3D floor:** the Devices button no longer keeps "The devices could not be loaded" as its tooltip after a later try loads them.
- **Image export:** the download button gets its "Download as an image" tooltip back once an export works after one that failed.
- **Background layers:** a second PDF chosen while the first is converted is the one the form sends. The slower conversion used to win, and Submit came back before the second had finished.
- **Layout editor:** picking a rack from the panel while a layer is calibrated ends the calibration, so the next click on the plan puts the rack down. The click went to the layer before, and the rack stayed on the panel. Undo also closes a scale that was half set.
- **Layout editor:** editing waits while Save writes the layout. A rack moved during a save was shown as saved but kept its old place on the server, and a second Save could start before the first had finished.
- **World map:** Ctrl + click (Cmd + click on a Mac) on a site opens it in a new tab, as a link does. It opened in the same tab.
- **Pages:** a floor, a rack, a site or the world map opened by a link no longer stays empty on a NetBox with Turbo Drive on the page. These pages now ask Turbo for a full page load. ([#6](https://github.com/antoinekh/netbox-spatial-lens/pull/6) by [@cbeye-netbox](https://github.com/cbeye-netbox))

## v0.6.0 (2026-11-17)

### Upgrade notes

- **Settings renamed.** `enable_builtin_overlays` and `default_overlay` are now `builtin_rack_colourings` and `default_rack_colouring`. In the same way, `enable_builtin_device_overlays`, `default_device_overlay`, `enable_builtin_site_overlays` and `default_site_overlay` are now `builtin_device_colourings`, `default_device_colouring`, `builtin_site_colourings` and `default_site_colouring`. An old name in `PLUGINS_CONFIG` is ignored.
- **URL parameter renamed.** The colouring of a floor and of a site page is `?colour=`, and the colouring of the sites on the world map is `?sites=`. Both were `?overlay=`. A saved link with `?overlay=` opens with the default colouring.
- **A colouring from another plugin must be rewritten.** The functions `register_overlay`, `register_device_overlay` and `register_site_overlay`, and the classes `RackValue` and `LegendEntry`, are replaced by `netbox_spatial_lens.extend`. The table "Upgrading a colouring from 0.5" in `docs/extending.md` gives each change.
- **REST API.** `floors/<id>/layout/` takes `colour=` in place of `overlay=`, and returns the key `colouring` in place of `overlay`.

### Added

- **Background layers:** the layout editor has a Background layers panel to show or hide a layer, change its order and its opacity, and calibrate it. Calibrate lets you drag the layer, pull a corner to resize it at the proportions of the image, type a rotation, and use Set scale: click two points and give the real distance between them. The changes share Undo, Redo and Save with the racks.
- **Background layers:** the layer form accepts a PDF. The browser converts its first page to a PNG with pdf.js before the upload, so the server still stores images only. The new `pdfjs_base` setting says where pdf.js loads from; empty turns the conversion off. The API and the import still take images only.
- **Redundancy colouring:** a new colouring on the floor and in the rack shows which devices reach only one power feed. In the rack, a device is on two or more feeds, on one feed, or has no feed traced, and its hover card names the feeds and their panels. On the floor, the worst device decides the colour of the rack, and the label counts them: "3 of 40 devices on one feed". A PDU is not judged for its single inlet. Two feeds of one panel count as two; the label names the panel. The chain is followed through one PDU: a device behind two PDUs in a chain shows "No feed traced".
- **World map:** a circuit has a hover card, as a site has: its ID, status, two ends, provider, type, tenant and commit rate. A selected circuit keeps its card on the map, with a link that opens the circuit in NetBox. The close button of the card clears the selection.
- **World map:** the circuits have their own colouring, as the sites do: provider, type, status or tenant. The circuit legend follows it and filters by it, and the hover card of a circuit names the reading. The URL keeps it as `?circuits=`. The new settings `builtin_circuit_colourings` and `default_circuit_colouring` choose what is offered, and another plugin can add a colouring of the circuits.
- **Image export:** a button on the floor, the rack and the world map downloads the drawing as a PNG, with a title, the date and the legends. The image shows what is on screen: the camera, the zoom, the filters and the picked bands. A background layer that the browser cannot read is left out, and the image says so.

### Changed

- **Extending:** one interface for every colouring, in `netbox_spatial_lens.extend`. A colouring is a function with the `@colouring(level, name, ...)` decorator, in a module named `spatial_lens` in your plugin. The plugin finds that module by itself: there is no call from `ready()`, and the order of `PLUGINS` does not matter. One broken extension is logged and does not stop the others.
- **Extending:** a colouring returns a `Reading` for each item. The gauge is explicit (`gauge=0.62`), no data is an item left out, and a reading names its legend band by key in place of a match on the colour. A reading can add lines to the hover card with `facts`. A colouring without bands gets a distinct colour for each label by itself.
- **Extending:** `Band` and `Scale` declare a legend, and the plugin's own scales `UTILISATION` and `COMPLETION` are public. `Scale.reading(percent, label)` gives the band and the gauge in one call.
- **Extending:** the function gets a `context` with the reader (`user`), what is drawn (`scope`: the floor or the rack) and `visible(queryset)`, which restricts a queryset to what the reader may view. In the rack view, the function gets `Device` objects, and the port counts and the power are in `context.mounted`.
- **REST API:** in `floors/<id>/layout/`, each legend entry has its `band` key and its `count`, and each rack has its `band`.
- **Docs:** every capture of the README and of the extending page is retaken on this version, and the README shows the calibration of a background layer.

## v0.5.0 (2026-11-16)

### Upgrade notes

- Run `manage.py migrate` after the upgrade: migration `0004` adds the minimum size of a floor and of a background layer.
- A link saved with a picked legend band opens with nothing picked. Bands are now named in the link, not given as a colour.
- For a colouring registered by another plugin with fixed bands, the key of a band is its label as a slug (`90-and-over`). The colours still place a value in its band, so no change is needed in the colouring.

### Added

- **Import:** floors, rack placements and background layers can be imported from CSV, YAML or JSON with the Import button of each list. A row names its site, then the floor and the rack by name. The button was shown before, with no page behind it.
- **Layout editor:** Undo and Redo (buttons, Ctrl + Z and Ctrl + Shift + Z) for every move, rotation, placement and removal until Save. The toolbar shows the position and the rotation of the selected rack. The arrow keys move the selected rack by one grid step, or by one centimetre with Shift.

### Changed

- **3D drawings:** the stage is as tall as the window leaves, so the whole room or rack is on the first screen, and a camera preset is fitted again when the window changes size. The world map and the 2D plan follow the same rule.
- **Floor in 3D:** rack names no longer overlap. A name gives way to a nearer one and comes back when you zoom in, turn the room or hover its rack.
- **Toolbars:** only the colouring keeps the primary colour. The 3D and 2D switch, Cable runs, the camera presets and the display controls are neutral buttons, and the Names button says its name.
- **Figures and site page:** the figures above a drawing stand on the card itself instead of each in a grey tile, with a dot in the colour of their band. On the site page each room is a NetBox card, no longer a box inside a card, and the racks on no floor have a card of their own.
- **Floor plans:** a floor opened with no colouring named uses the first colouring that has data when the default one has none, and the legend says which one had no data. A floor with no feed recorded opened all grey on Power. A colouring named in the URL is kept as it is.
- **Floor plans:** the rack table has the look of a NetBox list and scrolls in its own area with its headings held at the top, and the legend column stays in view while the page scrolls.
- A legend band picked in a shared link is named, not given as a colour: `#band-racks=90-and-over`, a provider's name for a circuit band and the kind for a cable band. A link saved before this change loses its band and opens with nothing picked.
- **Legends:** the "No data" row is listed only when something falls in it. The map legends are named "Sites by group" and "Circuits by provider". In the rack view, a legend band picked over the device images switches the rack to Colour.
- **Legends:** a picked band no longer has a blue bar on its left edge; the darker row and the bold text mark it.
- **Filtered state:** what a legend band, the find box or a finder leaves out is dimmed less (35 % on the plans and the map, 30 % for cabinets in 3D), so the room keeps its shape. A finder lists only the rows the legend leaves in and says how many. The world map moves to the sites of the picked bands, and back to the estate when the band is cleared.
- **Cable runs:** with Cable runs on, the runs between racks rest faint and the runs of the rack under the pointer are drawn in full, on the 2D plan and in 3D. The hover card of a rack says what it is cabled to, for example "12 cables to 2 racks, 3 off the floor".
- **Pages:** the world map has a page title. On the floor page and in the layout editor, the way up ("World map / site") is in the NetBox breadcrumb above the title, and no longer in a second strip inside the card. The site and rack tabs keep the strip, because their breadcrumb belongs to NetBox.
- **Docs:** the README shows a 15 second showreel video below the introduction.
- **Docs:** the six captures of the README are retaken on this version.
- **Docs:** the README no longer carries the "Not stable yet" warning, and the section "Where the ideas come from" is collapsed until opened.

### Performance

- **World map:** the racks and the devices of the sites are counted in one query each. Counted together, the database joined every rack of a site with every device of it, so a site of 500 racks and 20,000 devices cost ten million rows.
- **Floor Devices view:** the server answers faster on a large floor. The tags of all the devices are read in one query, and each device type and role is read once instead of once per device: about 1 s before and 350 ms after on a hall of 80 racks and 2,200 devices.
- **Rack view:** the cable queries of a rack no longer join the cable table to sort their rows.
- **Floor plans:** the cable run queries no longer join and sort on the cable table, which the totals do not need, and the racks not yet placed are counted by the database instead of read in full.

### Fixed

- In the 3D drawings, the rack names no longer draw over the hover card and the stage controls.
- The floor plan, the layout editor and the port allocation bars are drawn correctly for a reader whose language writes a comma for the decimal mark (French, German). The numbers in the SVG were written with the comma, so the racks were drawn at wrong positions.
- The world map counts only the racks and the devices the reader may view. The site markers, the hover cards and the figures above the map counted every rack and device of a site.
- In the layout editor, a second Save after a failure sends only the changes that failed. It sent every change again, so a rack placed by the first Save was refused by the second, and the editor could not finish the save.
- The rack view draws a cable between a mounted device and a device of the same rack that has no U position. The cable was dropped when its A end was on the device with no position.
- The power figure of a rack on the floor agrees with NetBox in three more cases: a PDU inlet that declares its own draw, a PDU fed by another PDU, and a PDU with a second inlet that no feed of the rack supplies. The floor and the rack view now use the same calculation.
- With Cable runs on, a cable to something of the same site that stands in no rack (a power feed, a wall-mounted device) is drawn as "Off the plan". It was drawn and counted as "To another site", under the name of its own site.
- The world map does not draw a provider network the reader may not view, nor the circuits that end on it.
- A floor needs a width and a depth above zero, and a background layer a width and a height above zero. A zero or negative size was accepted and gave a plan that could not be drawn. Run `manage.py migrate` after the upgrade.
- In the rack view, a cable between two ports of one device is listed once under that device, not twice.
- On the 2D plan and in the layout editor, the name of a rack turned to face down the plan is upright. It was drawn upside down.
- On the 2D plan, a cable run recedes with its racks when a legend band, the find box or a finder narrows the room, as it does in 3D. The runs stayed at full strength over the dimmed racks.
- The world map opens with every site clear of the legends panel, and a picked band is counted against the sites ("Europe: 4 of 29 sites"), the figure above the map.
- The open Sites or Circuits button keeps a readable text colour, a link pasted into a tab that already shows the page is applied, and the cable finder of a rack also finds a cable by its kind, such as "power".

## v0.4.0 (2026-09-22)

- **CI:** GitHub Actions run ruff and the test suite on NetBox 4.7 with Python 3.12 to 3.14, with and without netbox-branching, and publish a GitHub release to PyPI with trusted publishing. The PyPI page gets the README with its captures and links pointed at the release tag.
- **Floor Devices view:** moves more smoothly in a large room: about a quarter of the draw calls per frame on a hall of 80 racks (21,700 before with 1,500 devices, 5,700 after with 1,750). Each device is three draw groups instead of six and shares its box with devices of the same size, the devices of a rack share one chassis material and leave the shadow to the cabinet, each cabinet frame is three merged meshes, and a device's name is painted on a canvas only for a face that has no image.
- **Docs:** retook every 3D capture on a hall of 80 racks in eight rows of ten, to show the plugin at data centre scale, and added a capture of the Devices view narrowed to one row by the find box.
- **Docs:** `extending.md` covers colourings and custom field filters together, with a tested example and a capture for each level.

## v0.3.0 (2026-09-15)

- **Renamed:** the plugin is now NetBox Spatial Lens. Install `netbox-spatial-lens`, and use `netbox_spatial_lens` in `PLUGINS` and `PLUGINS_CONFIG`. The URLs move to `/plugins/spatial-lens/` and `/api/plugins/spatial-lens/`, the rack and site tabs to `spatial-lens/`, the permissions to `netbox_spatial_lens.*`, and the commands to `lens_enrich` and `lens_autoplace`. The migrations were rewritten under the new name, so an existing install must drop its `netbox_atlas_*` tables and migrate again.
- **Menu:** the Spatial Lens entry in NetBox's navigation now has the layers-search icon instead of the floor plan.
- **Site page:** every room is read in one pass, so a site with many rooms costs the same number of queries as a site with one.
- **Docs:** retook every capture under the new name, listed every `lens_enrich` flag, and run `lens_enrich` again after `lens_autoplace` in the first start, so each new floor gets a plan.

## v0.2.0 (2026-09-15)

- **Rack view:** now drawn in 3D with Three.js, replacing the 2D elevation: device type front and rear images, every cable through the cable managers, camera presets.
- **Floor view:** opens in 3D, with cabinets at their real position, rotation and height, coloured by the overlay, cable runs arcing over the racks, and a switch back to the 2D plan.
- **Floor Devices view:** opens every rack to show its real devices and their images, served by the new `GET /api/plugins/atlas/floors/<id>/devices/`.
- **Setting:** `three_base` says where Three.js loads from, for sites with no internet access.
- **Fixed:** OpenStreetMap tiles on the world map load again; the page now sends its origin as `Referer`.

## v0.1.0 (2026-09-15)

First version.

### Added

- **World map:** sites on a MapLibre globe, sized by rack count and coloured by group, status, tenant or region, with the circuits between them coloured by provider.
- **Site page:** a tab on NetBox's site page that draws every room in the site as a small plan, and lists the racks that stand on no floor.
- **Floor plans:** racks at their real positions, coloured by power, cooling, space or role, with a gauge on each rack, a background plan (PNG, JPEG, WebP or GIF), cable runs, zoom and a sortable rack table.
- **Layout editor:** drag, rotate and place racks, or lay them out automatically.
- **Rack view:** the front and rear faces with ports, cabling, reserved units and free space, coloured by role, status, tenant, cabling or power.
- **Tracing:** a network path through patch panels to a provider, and a power chain from socket to feed.
- **Legends and finders that filter:** pick several legend bands, tick rows, find racks and devices by name or asset tag, and narrow them by tag or by a select custom field; what you picked is kept in the URL.
