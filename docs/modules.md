# Modules

What each part of the plugin holds. The Python modules are under `netbox_spatial_lens/`, the scripts under `netbox_spatial_lens/static/netbox_spatial_lens/`.

| Module | Holds |
|---|---|
| `models` | `Floor`, `RackPlacement`, `LocationPlacement` and `FloorLayer`, geometry only |
| `signals` | Removing a background image from storage when no layer uses it any more |
| `layout` / `world` | Turning those into a drawing |
| `areas` | The locations drawn on floors as areas: the racks and floors under each, counted in bulk, and where a click on one leads |
| `area_labels` | Where each area's name stands: inside it, broken between its words where one line is too wide, or beside it on a leader, clear of the racks and of the other names |
| `buildings` | A site as buildings and storeys: a location with a floor level is a storey, its root location its building, the storeys of a building are ordered by level, and each floor's card is filed under them |
| `ip_space` | The IP space as a heat map, one VRF at a time: each prefix placed along a Hilbert curve at its real place and size, the usage of every prefix worked out from data read once for every space drawn, the free blocks, the VRF a space opens on, and the way down to a space |
| `beta` | The features in beta: their names, whether the `beta_features` setting turns one on, and the badge they wear |
| `elevation` / `scene` | A rack in rack units, then the same rack in millimetres for the 3D drawing, with every cable routed through the cable managers |
| `floor_scene` | A floor in millimetres for the 3D drawing: cabinets, the background layers, the arcs between racks and the cabling to the walls, and each rack's devices for the Devices view |
| `cabling` / `ports` / `power` / `floor_cabling` | Resolved in bulk, never per object |
| `tracing` | Following a path end to end, and a power chain past the PDU |
| `extend` | The public interface for another plugin: what a colouring is written with |
| `colouring` | What every colouring shares: levels, readings, bands and scales, the context, the legend rules, and the one registry that finds the `spatial_lens` module of each installed app |
| `rack_colourings` / `device_colourings` / `site_colourings` / `circuit_colourings` / `location_colourings` | The built-in colourings of each level; `location_colourings` also decides which one the areas of a floor wear |
| `stats` | The figures in the strip above a drawing |
| `palette` | Every colour that carries meaning, in one place |
| `tags` | The tags in use on a floor or in a rack, for the Tags finder |
| `field_filters` | Custom fields offered as filters, the way tags are |
| `geometry` | Footprints, the scale, and the one type size a drawing gets |
| `templatetags/lens` | Static URLs that change whenever the file does, the palette as CSS variables, and the import map of every page with a script |
| `page.js` | What every level starts alike, in order: the view state, the legends, the finders and the export, the page's own drawing, then what the link asked for (`startPage`) |
| `core.js` | What every script shares: the event names, escaping text for markup, reading a page's config, reading what a template always writes (an element, a data attribute), a canvas as a PNG, wording a failure, following a click as a link would, and whether the page is dark, the reader asks for less motion and the browser has WebGL |
| `cards.js` | The hover card as data, and how the plan and the map show it as markup and a 3D stage as lines |
| `kinds.js` | The kinds of object the drawings show (rack, cable, area, device, site, circuit, prefix): the item of each, read from an element or made from a 3D scene, how a page finds it, what the find box matches, what it joins, and its hover card |
| `legend.js` | Picking bands, shared by all three levels |
| `finder.js` | Searching and ticking a long list, shared by the map and the rack |
| `state.js` | What a drawing is narrowed to, kept in the URL hash |
| `export.js` | A drawing as a PNG with its title and legends, shared by the floor, the rack and the map |
| `zoom.js` | Zooming into a floor plan and moving round it, on the floor page and in the editor |
| `floor.js` | The floor page's entry |
| `plan.js` | The floor page's drawing: the 3D and 2D switch, the plan's hover card, the find box and the rack table, then the 3D room |
| `floor3d.js` | The floor on a 3D stage: cabinets or devices, cabling, filters and the hover card |
| `stage3d.js` | What every 3D drawing shares: loading Three.js, light and shadow, labels, the hover card and clicks, the camera and its views, and the message shown when it cannot be drawn |
| `cabinet3d.js` | A cabinet and its devices as meshes, shared by the rack and the floor's Devices view: a mesh per device for the rack, one mesh per rack for the floor, with the names in one atlas |
| `atlas.js` | Many small pictures packed into a few texture pages, such as the name faces of a room's devices |
| `batch.js` | Many meshes joined into one index grouped by material, keeping the object each triangle came from for picking |
| `rack3d.js` | The rack on a 3D stage: device images, cables and selection |
| `rack.js` | The rack page's entry |
| `rack_panel.js` | The rack page's drawing: the column beside the rack (port allocation, cabling, reservations and the traced path), then the rack in 3D |
| `world.js` | The world page's entry |
| `world_map.js` | The world page's drawing: the MapLibre globe, and the message shown when it cannot be drawn |
| `ip.js` | The IP space page's entry |
| `ip_space.js` | The IP space page's drawing: the hover card, the labels that keep one size on screen, and the find box |
| `editor.js` | The layout page's entry |
| `layout_editor.js` | The layout editor: dragging and saving a placement, undo and redo, and the parts that register with it |
| `areas.js` | The locations on a floor in the layout editor, a part of it: put down, move, reshape and take off |
| `layers.js` | The background layers in the editor: show, order, fade and calibrate them |
| `layer_upload.js` | The layer form's entry |
| `pdf_layer.js` | A PDF chosen on the layer form, converted to PNG with pdf.js before it is sent |
| `lens.css` | The styles of every page, drawn from the palette's CSS variables |

The scripts are ES modules, with no build step and nothing shared through `window`. Each page writes `{% lens_scripts '<entry>' %}` in its head: a full page load under Turbo Drive, since a module runs once per document, an import map, which maps every script as `lens/<name>` at a URL that changes with the file, a `modulepreload` of every module the entry imports, read from `modules.json`, so the browser requests them all at once, and the entry module. An entry only starts what other modules hold, and no other module does anything when it is imported, so every module other than an entry imports in a Node test without a page (`tests/js/modules.test.mjs`). The floor, the rack and the world entries call `startPage(draw)` (`page.js`), the one place that keeps the order: `startViewState()`, `setupLegends(state)`, `setupFinders(state)`, `setupExport()`, then `draw` with those parts, then `legend.restore()` and `finder.restore()` last, so the bands and ticks a link carries reach every listener like a click. A page that keeps no view state, such as the layout editor, does not start one.

A drawn object is a kind. The plan template marks each one with `data-lens-kind`, and the plan, the editor, the zoom and the 3D room ask its kind in `kinds.js` rather than naming a class: a new object on a floor, such as an area or a power panel, is one more kind there and an element that carries its name. Each kind has one item: a plan kind reads it from its element, and an adapter (`RACK.fromScene`, `CABLE.fromRun`, `CABLE.fromExit`, `DEVICE.fromScene`) makes the same item from a 3D scene, so its hover card, data that `cards.js` shows as markup on the plan and the map and as lines on a 3D stage, reads the same in 2D and in 3D.

To add a colouring from another plugin, filter by custom fields, or read a floor through the REST API, see [extending.md](extending.md).
