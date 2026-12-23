# Configuration

Every setting is optional. Set them under `PLUGINS_CONFIG['netbox_spatial_lens']` in NetBox's `configuration.py`.

| Setting | Default | What it does |
|---|---|---|
| `beta_features` | `[]` | The features in beta to turn on: a list from `'ipam-heatmap'`. See [Features in beta](#features-in-beta). |
| `default_rack_width` | `600` | Width in millimetres used for a rack with no outer width recorded. Such a rack is marked as estimated. |
| `default_rack_depth` | `1070` | Depth in millimetres used for a rack with no outer depth recorded. |
| `grid_size` | `10` | Grid the layout editor snaps to, in centimetres. `0` turns snapping off. |
| `filter_custom_fields` | `[]` | Custom fields to offer as filters, the way tags are: a list of field names. See [Filter by](extending.md#filter-by). |
| `floor_level_field` | `''` | The custom field on a location that holds its floor level: a decimal (or integer) field such as `floor_level`, with 0 for the ground floor, 1 for the floor above it and -1 for the first basement. A location with a level is a storey, and its root location is its building, so the site page files a site's floors by building and by storey from the top down. A root location with a level is a storey of no building, and two storeys on one level are listed by name. Empty, or a site whose locations have no level, keeps the site page one grid. |
| `front_cabled_roles` | `['switch', 'router', 'firewall', 'spine', 'leaf']` | Which devices are cabled at their front in the rack view: a list of words, matched against the slug of the device's role. NetBox does not record which face a port is on, so the network, console and outlet cables of a matching device leave from its front and those of every other device from its rear. A patch panel's front and rear ports follow their names, and power inlets are always at the rear. A PDU is not in the list, so its outlets meet the power inlets at the rear: add `'pdu'` for PDUs with their outlets on the front. Empty turns the rule off: every cable then leaves from the back of the rack. |
| `builtin_rack_colourings` | `True` | Built-in colourings of the racks on a floor: `True` for all, `False` for none, or a list from `'power'`, `'cooling'`, `'space'`, `'role'`, `'redundancy'`. |
| `default_rack_colouring` | `'power'` | Rack colouring used on a floor and on the site page when the URL names none. |
| `builtin_device_colourings` | `True` | Built-in colourings of the devices in a rack: `True`, `False`, or a list from `'role'`, `'status'`, `'tenant'`, `'cabling'`, `'power'`, `'redundancy'`. |
| `default_device_colouring` | `'role'` | Rack colouring used when the URL names none. |
| `builtin_site_colourings` | `True` | Built-in colourings of the sites on the world map: `True`, `False`, or a list from `'group'`, `'status'`, `'tenant'`, `'region'`. |
| `default_site_colouring` | `'group'` | Site colouring used when the URL names none. |
| `builtin_circuit_colourings` | `True` | Built-in colourings of the circuits on the world map: `True`, `False`, or a list from `'provider'`, `'type'`, `'status'`, `'tenant'`. |
| `default_circuit_colouring` | `'provider'` | Circuit colouring used when the URL names none. |
| `builtin_location_colourings` | `True` | Built-in colourings of the locations drawn on a floor, such as the buildings of a site plan: `True`, `False`, or a list from `'space'`, `'power'`, `'status'`, `'tenant'`. Space and power add up the racks in the location and in every location under it. |
| `default_location_colouring` | `'space'` | Location colouring used on a floor with no racks when the URL names none. |
| `map_tile_url` | OpenStreetMap tiles | Raster tile URL for the globe. `{theme}` in the URL becomes `light` or `dark`. `None` draws the globe with no basemap. |
| `map_attribution` | OpenStreetMap credit | Credit shown on the map for the tiles. |
| `map_js` | MapLibre 5.6.1 on cdnjs | Where the browser loads MapLibre from. Empty turns the world map off. |
| `map_css` | MapLibre 5.6.1 on cdnjs | Where the browser loads MapLibre's stylesheet from. |
| `map_glyphs` | OpenMapTiles fonts | Font server for the site names on the map. `None` draws the map without names. |
| `pdfjs_base` | pdf.js 4.10.38 on jsDelivr | Where the background layer form loads pdf.js from, to convert a chosen PDF to PNG in the browser: a copy of the `pdfjs-dist` npm package, with `build/pdf.min.mjs` and `build/pdf.worker.min.mjs` under it. Empty turns the conversion off; the form then takes images only. |
| `three_base` | Three.js 0.186.0 on jsDelivr | Where the browser loads Three.js from for the rack view and the 3D floor: a copy of the `three` npm package, with `build/three.module.js` and `examples/jsm/` under it. Empty turns both 3D drawings off; the floor then opens in 2D. |

A name in a URL that no colouring answers to falls back to the default, and then to the first colouring registered, so an old link still opens.

To add a colouring of your own, or to filter by custom fields, see [Extending](extending.md).

## Features in beta

A feature in beta is off until `beta_features` names it: it has no menu item, and its page answers 404. Where it is on, its menu link wears a **Beta** badge and its pages open on a banner that says so. It may change, or go away, in a later release.

| Name | Feature |
|---|---|
| `ipam-heatmap` | The [IP space](ip-space.md) page: the address space as a heat map |

```python
PLUGINS_CONFIG = {
    'netbox_spatial_lens': {
        'beta_features': ['ipam-heatmap'],
    },
}
```

Restart NetBox after a change, as for any setting: the menu is built when it starts. A name no feature answers to is logged as a warning and skipped, so a feature that leaves beta does not stop NetBox from starting.

## A site with no internet access

The world map, the rack view and the 3D floor need a browser with WebGL, and a copy of MapLibre and of Three.js it can reach. The tiles and the fonts are optional. Host the libraries yourself, and point the settings at your own servers, or turn the optional parts off:

```python
PLUGINS_CONFIG = {
    'netbox_spatial_lens': {
        'map_js': 'https://static.example.internal/maplibre-gl/5.6.1/maplibre-gl.min.js',
        'map_css': 'https://static.example.internal/maplibre-gl/5.6.1/maplibre-gl.min.css',
        # Your own tile server, or None for a globe with no basemap.
        'map_tile_url': 'https://tiles.example.internal/{z}/{x}/{y}.png',
        'map_attribution': 'Internal tiles',
        # Your own glyph server, or None for a map without site names.
        'map_glyphs': None,
        # A copy of the `three` npm package, unpacked as published.
        'three_base': 'https://static.example.internal/three/0.186.0/',
        'pdfjs_base': 'https://static.example.internal/pdfjs-dist/4.10.38/',
    },
}
```

The 2D floor plan needs nothing from the network. When the 3D floor cannot be drawn, the floor opens in 2D and the 3D button says why.

The world map sends the page's origin, and nothing more, as the `Referer` of each tile request. OpenStreetMap's tile servers refuse a tile requested without one, and NetBox's own `Referrer-Policy` would otherwise leave it out.

## A Content Security Policy

From NetBox 4.8, the `SECURE_CSP` setting sends a Content Security Policy. Every script tag of the plugin carries the page's nonce, as NetBox's own do. With the default settings, this policy lets every page draw:

```python
from django.utils.csp import CSP

SECURE_CSP = {
    'default-src': [CSP.SELF],
    'script-src': [CSP.SELF, CSP.NONCE, 'https://cdn.jsdelivr.net', 'https://cdnjs.cloudflare.com'],
    'style-src': [CSP.SELF, CSP.UNSAFE_INLINE, 'https://cdnjs.cloudflare.com'],
    'img-src': [CSP.SELF, 'data:', 'blob:'],
    'connect-src': [CSP.SELF, 'https://tile.openstreetmap.org', 'https://fonts.openmaptiles.org'],
    'worker-src': [CSP.SELF, 'blob:'],
}
```

The hosts are those of `three_base`, `pdfjs_base`, `map_js`, `map_css`, `map_tile_url` and `map_glyphs`: change them with those settings. `style-src` needs `'unsafe-inline'` because the colours of a drawing are in style attributes, as they are on NetBox's own pages.

An image on another host needs that host in `img-src`: a floor background linked by its external URL, or any uploaded background or device type image when NetBox keeps its media on another host. For a background, add the host to `connect-src` too, or the PNG export leaves it out.
