from netbox.plugins import PluginConfig

__version__ = '0.8.0'


class SpatialLensConfig(PluginConfig):
    name = 'netbox_spatial_lens'
    verbose_name = 'NetBox Spatial Lens'
    description = 'World map, floor plans and rack elevations for NetBox, recoloured by power, cooling and space'
    version = __version__
    base_url = 'spatial-lens'
    # The rack cooling fields this plugin colours by (cooling_capability, cooling_capacity)
    # arrived in NetBox 4.7, so there is no earlier release to support.
    min_version = '4.7.0'
    max_version = '4.8.99'
    default_settings = {  # noqa: RUF012
        # The features in beta to turn on, by name: 'ipam-heatmap', the IP space page. A feature
        # that is not named has no menu item and its page answers 404.
        'beta_features': [],
        # Footprint used when a rack declares no outer_width or outer_depth, in millimetres.
        # 600x1070 is a standard 19-inch cabinet. A rack drawn at this size is reported as
        # estimated rather than silently passed off as measured.
        'default_rack_width': 600,
        'default_rack_depth': 1070,
        # Grid the editor snaps to, in centimetres. 0 disables snapping.
        'grid_size': 10,
        # Custom fields offered as filters, the way tags are, on the floor (racks) and in the rack
        # view (devices): a list of field names. Only select and multiselect fields are used.
        'filter_custom_fields': [],
        # The custom field on a location that holds its floor level: 0 for the ground floor, 1 above
        # it, -1 below. A location with a level is a storey, so the site page files its floors by
        # building and storey; empty, or a site with no level, keeps the site page one grid.
        'floor_level_field': '',
        # Which devices have their ports on their front, for the cabling in the rack view: a list
        # of words, and a device whose role's slug contains one of them is cabled at its front.
        # NetBox does not record which face of a device a port is on, so the drawing goes by the
        # role: the network, console and outlet cables of a switch leave from its faceplate, those
        # of a server from its back. Three kinds of port need no entry here. A patch panel's front
        # and rear ports are named for their faces, and a power inlet is at the rear of anything.
        # A PDU is not in the list: a rack PDU is mostly mounted with its outlets to the back, where
        # the power inlets are. Add 'pdu' for PDUs that have their outlets on the front.
        # An empty list turns all of this off: every cable then leaves from the back of the rack.
        'front_cabled_roles': ['switch', 'router', 'firewall', 'spine', 'leaf'],
        # The built-in colourings offered on each level: True for all, False for none, or a list
        # of names. Then the colouring a drawing opens with when its URL names none.
        #
        # The racks on a floor: 'power', 'cooling', 'space', 'role' and 'redundancy'.
        'builtin_rack_colourings': True,
        'default_rack_colouring': 'power',
        # The devices in a rack: 'role', 'status', 'tenant', 'cabling', 'power' and 'redundancy'.
        'builtin_device_colourings': True,
        'default_device_colouring': 'role',
        # The sites on the world map: 'group', 'status', 'tenant' and 'region'.
        'builtin_site_colourings': True,
        'default_site_colouring': 'group',
        # The circuits on the world map: 'provider', 'type', 'status' and 'tenant'.
        'builtin_circuit_colourings': True,
        'default_circuit_colouring': 'provider',
        # The locations drawn on a floor as areas, such as the buildings of a site plan: 'space',
        # 'power', 'status' and 'tenant'.
        'builtin_location_colourings': True,
        'default_location_colouring': 'space',
        # Tiles for the world map. OpenStreetMap's own tiles are the default because they
        # need no API key; CARTO's basemaps now watermark every tile without one. Point this
        # at your own tile server, or set it to None, on a site with no egress. Without tiles
        # the globe is drawn on a plain ground, with the same sites and circuits on it.
        #
        # A URL containing {theme} gets 'light' or 'dark' substituted, so a basemap offering
        # both follows the NetBox theme.
        'map_tile_url': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
        'map_attribution': '&copy; OpenStreetMap contributors',
        # Where MapLibre is served from. Bundling it would put a minified library in a Python
        # package; naming it here lets a deployment host its own copy instead.
        #
        # MapLibre rather than Leaflet because it draws a globe: zoomed out, an estate on two
        # continents reads as one earth rather than as a strip of repeating flat maps with the
        # same site on it three times, and there is no antimeridian to fall off. It needs WebGL:
        # a browser without it, or one that cannot load these two files, is told so on the page,
        # and the figures, legends and lists there still work.
        'map_css': 'https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/5.6.1/maplibre-gl.min.css',
        'map_js': 'https://cdnjs.cloudflare.com/ajax/libs/maplibre-gl/5.6.1/maplibre-gl.min.js',
        # Where the map's letters come from. A raster basemap carries no fonts of its own, and a
        # renderer that draws its own labels needs them. Point this at your own glyph server on
        # a site with no egress; without it the markers are drawn and the names are not.
        'map_glyphs': 'https://fonts.openmaptiles.org/{fontstack}/{range}.pbf',
        # Where the 3D rack and floor drawings load Three.js from: a copy of the `three` npm
        # package, laid out as published, so `build/three.module.js` and `examples/jsm/` sit under
        # it. Pinned, because the addons under `examples/jsm/` must come from the same release as
        # the core. Empty turns both drawings off: the rack page keeps its panels and figures, and
        # the floor opens on its 2D plan.
        'three_base': 'https://cdn.jsdelivr.net/npm/three@0.186.0/',
        # Where the background layer form loads pdf.js from, to turn a chosen PDF into a PNG in the
        # browser: a copy of the `pdfjs-dist` npm package, with `build/pdf.min.mjs` and
        # `build/pdf.worker.min.mjs` under it. Empty turns the conversion off, and the form then
        # takes images only.
        'pdfjs_base': 'https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/',
    }

    def ready(self) -> None:
        super().ready()

        from . import signals  # noqa: F401  (connects the receivers)
        from .beta import warn_of_unknown_names

        warn_of_unknown_names()


config = SpatialLensConfig
