"""
Views.

The floor view and the editor draw the same picture from the same data. The editor adds drag
and rotate, and saves through the REST API rather than through a private endpoint of its own,
so there is one way to write a placement and one set of permissions guarding it.
"""

from urllib.parse import urlencode

import netaddr
from circuits.models import Circuit, ProviderNetwork
from dcim.models import Device, Location, Rack, Site
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Prefetch, QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from ipam.models import Aggregate, IPAddress, IPRange, Prefix
from netbox.object_actions import AddObject, BulkDelete, BulkExport
from netbox.plugins import get_plugin_config
from netbox.views import generic
from utilities.views import ViewTab, register_model_view

from netbox_spatial_lens import filtersets, forms, tables
from netbox_spatial_lens.areas import build_areas, editor_config, placeable_locations
from netbox_spatial_lens.beta import BetaFeature, is_enabled
from netbox_spatial_lens.buildings import RoomCard, file_cards, location_levels
from netbox_spatial_lens.cabling import kind_legend
from netbox_spatial_lens.colouring import Level, registry
from netbox_spatial_lens.elevation import build_elevation, rack_summary
from netbox_spatial_lens.field_filters import cells_for, field_filters
from netbox_spatial_lens.floor_cabling import build_floor_exits, build_floor_runs, cabling_facts, cabling_legend
from netbox_spatial_lens.floor_scene import build_floor_scene
from netbox_spatial_lens.geometry import floor_viewport, metre_ticks, rack_footprint_cm
from netbox_spatial_lens.ip_space import (
    THUMBNAIL_SMALLEST,
    ColourBy,
    SpaceCard,
    build_ip_space,
    choose_vrf,
    path_to,
    read_holdings,
    read_vrf_choices,
    space_roots,
)
from netbox_spatial_lens.layout import (
    build_layout,
    build_layouts,
    drawn_layers,
    floor_summary,
    rack_rows,
    settle_colouring,
    unplaced_racks,
)
from netbox_spatial_lens.location_colourings import colour_floor
from netbox_spatial_lens.models import CM_PER_UNIT, Floor, FloorLayer, LocationPlacement, RackPlacement, fits_its_floor
from netbox_spatial_lens.palette import (
    HIGHLIGHT,
    HIGHLIGHT_DARK,
    LABEL,
    LABEL_DARK,
    LABEL_HALO,
    LABEL_HALO_DARK,
    STATUS_COLOURS,
)
from netbox_spatial_lens.ports import rack_allocation
from netbox_spatial_lens.scene import build_scene
from netbox_spatial_lens.tags import tags_in_use
from netbox_spatial_lens.templatetags.lens import three_base
from netbox_spatial_lens.tracing import trace_from
from netbox_spatial_lens.world import build_world

__all__ = (
    'FloorBulkDeleteView',
    'FloorBulkEditView',
    'FloorBulkImportView',
    'FloorDeleteView',
    'FloorEditView',
    'FloorLayerBulkDeleteView',
    'FloorLayerBulkEditView',
    'FloorLayerBulkImportView',
    'FloorLayerEditView',
    'FloorLayerListView',
    'FloorLayoutView',
    'FloorListView',
    'FloorView',
    'LocationLensView',
    'LocationPlacementBulkDeleteView',
    'LocationPlacementDeleteView',
    'LocationPlacementEditView',
    'LocationPlacementListView',
    'RackLensView',
    'RackPlacementBulkDeleteView',
    'RackPlacementBulkEditView',
    'RackPlacementBulkImportView',
    'RackPlacementDeleteView',
    'RackPlacementEditView',
    'RackPlacementListView',
    'TraceView',
    'WorldView',
)


def three_stage_config() -> dict:
    """
    What a page drawing on a 3D stage (`stage3d.js`) tells it about Three.js: whether it may load
    it at all, and from where. Merged into the drawing's own config.
    """
    base = three_base()
    return {'enabled': bool(base), 'threeBase': base}


class FloorListView(generic.ObjectListView):
    # The site column reads `effective_site`, which for a floor bound to a location is the
    # location's site, so both are fetched with the floor.
    queryset = Floor.objects.select_related('site', 'location__site').annotate(placement_count=Count('placements'))
    table = tables.FloorTable
    filterset = filtersets.FloorFilterSet
    filterset_form = forms.FloorFilterForm


@register_model_view(Floor)
class FloorView(generic.ObjectView):
    queryset = Floor.objects.all()
    template_name = 'netbox_spatial_lens/floor.html'

    def get_extra_context(self, request, instance):
        named = request.GET.get('colour')
        colouring = registry.resolve(Level.RACKS, named)
        # Only the racks the reader may open. A placement is the plugin's own object and
        # NetBox will show it; the cabinet on the other end of it is not.
        racks = Rack.objects.restrict(request.user, 'view')
        devices = Device.objects.restrict(request.user, 'view')
        placed = build_layout(instance, colouring, racks=racks, devices=devices, user=request.user)
        # The locations drawn on this floor: the buildings of a site plan, the storeys of a section.
        areas = build_areas(
            [instance],
            racks=racks,
            locations=Location.objects.restrict(request.user, 'view'),
            user=request.user,
            placed_racks={instance.pk: placed},
        )[instance.pk]
        # A default with no data gives way, and the page says which one stood aside.
        decided = colour_floor(instance, placed, areas, colouring, named, user=request.user)
        # Custom fields offered as filters, like tags: each rack carries its values for the
        # finder and the table, and names them in its hover card.
        filters = field_filters((p.rack for p in placed), Rack)
        for p in placed:
            p.field_cells = cells_for(filters, p.rack)
            p.rack_facts.extend((cell.filter.label, cell.sort_value) for cell in p.field_cells if cell.values)
        view = floor_viewport(instance)
        step = int(view.step / 100)
        # Off by default: the runs are the answer to a specific question, and drawn over a
        # busy room unasked they are noise across every other colouring.
        show_runs = request.GET.get('runs') == '1'
        runs = build_floor_runs(placed) if show_runs else []
        # Drawn under the same toggle: a room whose only cabling leaves the building would
        # otherwise answer "show me the cabling" with an empty plan.
        exits = build_floor_exits(placed, instance, user=request.user) if show_runs else []
        cabled = cabling_facts(runs, exits)
        # One list for the plan and the 3D room, so the two draw the same backgrounds.
        layers = list(drawn_layers(instance, request.user))
        for p in placed:
            if p.rack.pk in cabled:
                p.rack_facts.append(('Cabling', cabled[p.rack.pk]))
        return {
            'trail': location_trail(instance.location, user=request.user, floor=instance),
            'floor3d_config': {
                **three_stage_config(),
                'scene': build_floor_scene(instance, placed, runs, exits, areas, layers).as_json(),
                # The devices in each rack, fetched only when the reader switches to them.
                'devicesUrl': reverse('plugins-api:netbox_spatial_lens-api:floor-devices', args=[instance.pk]),
                'colours': {'highlight': HIGHLIGHT, 'highlightDark': HIGHLIGHT_DARK},
            },
            'colourings': decided.offered,
            'colouring': decided.shown,
            'colouring_areas': decided.areas_coloured,
            'legend_group': decided.colours,
            'silent_colouring': decided.gave_way,
            'stats': floor_summary(instance, placed),
            # The scale, so the plan is a drawing rather than a picture of one.
            'view': view,
            'x_ticks': metre_ticks(instance.width_cm, step),
            'y_ticks': metre_ticks(instance.depth_cm, step),
            'legend': decided.legend,
            'placed_racks': placed,
            'areas': areas,
            'rack_rows': rack_rows(placed),
            'rack_tags': tags_in_use(p.rack for p in placed),
            'field_filters': filters,
            'unplaced_count': unplaced_racks(instance, racks=racks).count(),
            'layers': layers,
            'show_runs': show_runs,
            'runs': runs,
            'exits': exits,
            'cabling_legend': cabling_legend(runs, exits) if show_runs else [],
        }


@register_model_view(Floor, 'layout', path='layout')
class FloorLayoutView(generic.ObjectView):
    """
    The placement editor.

    It is a tab on the floor rather than a separate page, so leaving edit mode does not lose
    your place, and the permission it needs is the ordinary one for changing a placement.
    """

    queryset = Floor.objects.all()
    template_name = 'netbox_spatial_lens/floor_layout.html'
    tab = ViewTab(label='Edit layout', permission='netbox_spatial_lens.change_rackplacement')

    def get_extra_context(self, request, instance):
        view = floor_viewport(instance)
        step = int(view.step / 100)
        racks = Rack.objects.restrict(request.user, 'view')
        devices = Device.objects.restrict(request.user, 'view')
        can_change_layers = request.user.has_perm('netbox_spatial_lens.change_floorlayer')
        locations = Location.objects.restrict(request.user, 'view')
        placed = build_layout(instance, None, racks=racks, devices=devices)
        areas = build_areas(
            [instance], racks=racks, locations=locations, user=request.user, placed_racks={instance.pk: placed}
        )[instance.pk]
        return {
            'areas': areas,
            'can_change_areas': request.user.has_perm('netbox_spatial_lens.change_locationplacement'),
            'areas_config': editor_config(instance, request.user),
            'placeable_locations': placeable_locations(instance, locations),
            'trail': location_trail(instance.location, user=request.user, floor=instance),
            'placed_racks': placed,
            # What the editor may do besides moving a rack. The tab needs change; placing a rack
            # needs add and taking one off the floor needs delete, and a control the API would
            # refuse is not offered.
            'can_add': request.user.has_perm('netbox_spatial_lens.add_rackplacement'),
            'can_delete': request.user.has_perm('netbox_spatial_lens.delete_rackplacement'),
            # Each with its footprint, so a rack put down in the editor is drawn at its own size
            # rather than at a default one that changes on the next reload.
            'unplaced_racks': [(rack, *rack_footprint_cm(rack)) for rack in unplaced_racks(instance, racks=racks)],
            'grid_size': get_plugin_config('netbox_spatial_lens', 'grid_size'),
            # Every layer, shown or not, when the reader may change them: one switched off is
            # still one to switch on.
            'layers': drawn_layers(instance, request.user, every=can_change_layers),
            'can_change_layers': can_change_layers,
            'can_add_layers': request.user.has_perm('netbox_spatial_lens.add_floorlayer'),
            'unit_cm': CM_PER_UNIT[instance.unit],
            'view': view,
            'x_ticks': metre_ticks(instance.width_cm, step),
            'y_ticks': metre_ticks(instance.depth_cm, step),
        }


@register_model_view(Floor, 'edit')
class FloorEditView(generic.ObjectEditView):
    queryset = Floor.objects.all()
    form = forms.FloorForm


@register_model_view(Floor, 'delete')
class FloorDeleteView(generic.ObjectDeleteView):
    queryset = Floor.objects.all()


class FloorBulkImportView(generic.BulkImportView):
    queryset = Floor.objects.all()
    model_form = forms.FloorImportForm


class FloorBulkEditView(generic.BulkEditView):
    queryset = Floor.objects.all()
    filterset = filtersets.FloorFilterSet
    table = tables.FloorTable
    form = forms.FloorBulkEditForm


class FloorBulkDeleteView(generic.BulkDeleteView):
    queryset = Floor.objects.all()
    filterset = filtersets.FloorFilterSet
    table = tables.FloorTable


class RackPlacementListView(generic.ObjectListView):
    queryset = RackPlacement.objects.select_related('floor', 'rack', 'rack__site', 'rack__location')
    table = tables.RackPlacementTable
    filterset = filtersets.RackPlacementFilterSet
    filterset_form = forms.RackPlacementFilterForm


@register_model_view(RackPlacement, 'edit')
class RackPlacementEditView(generic.ObjectEditView):
    queryset = RackPlacement.objects.all()
    form = forms.RackPlacementForm


@register_model_view(RackPlacement, 'delete')
class RackPlacementDeleteView(generic.ObjectDeleteView):
    queryset = RackPlacement.objects.all()


def location_trail(location, user, floor=None) -> list:
    """
    The location and every location above it that the reader may view, the building first.

    The floor follows the trail where it is drawn, so its own location is left out when it has the
    floor's name, or the way up would say it twice in a row.
    """
    if location is None:
        return []
    trail = list(location.get_ancestors(include_self=True).restrict(user, 'view').only('pk', 'name'))
    if floor is not None and trail and trail[-1].pk == location.pk and trail[-1].name == floor.name:
        trail.pop()
    return trail


def _room(floor, placed, location=None, areas=()) -> RoomCard:
    """
    One floor as a card: its figures and a thumbnail of its plan.

    `location` is given only if the reader may view it, and `areas` are the locations drawn on it.
    """
    view = floor_viewport(floor)
    step = int(view.step / 100)
    return RoomCard(
        floor=floor,
        location=location,
        view=view,
        x_ticks=metre_ticks(floor.width_cm, step),
        y_ticks=metre_ticks(floor.depth_cm, step),
        placed=placed,
        areas=list(areas),
        # Only a plan with no racks draws its background, the one thing it has to show: each is a full-size image.
        layers=[] if placed else list(floor.layers.all()),
        stats=floor_summary(floor, placed),
    )


def lens_index(request, site, within=None) -> dict:
    """
    The floors of a site, or of the location `within` and those under it, filed by building and storey.

    Every query reads all the floors at once, so a site of many buildings costs what a site of one does.
    """
    floors = Floor.in_site(site, Floor.objects.restrict(request.user, 'view'))
    racks = Rack.objects.restrict(request.user, 'view').filter(site=site)
    if within is not None:
        under = within.get_descendants(include_self=True)
        floors = floors.filter(location__in=under)
        racks = racks.filter(location__in=under)
    drawn = FloorLayer.objects.restrict(request.user, 'view').filter(enabled=True)
    floors = list(floors.select_related('site', 'location').prefetch_related(Prefetch('layers', queryset=drawn)))
    # A building the reader may not view files its floors as loose, so no heading names it.
    locations = {
        location.pk: location
        for location in Location.objects.restrict(request.user, 'view')
        .filter(site=site)
        .only('pk', 'name', 'parent_id', 'site_id', 'custom_field_data')
    }
    # Read from the whole site's locations, so a room's tab files its floors as the site page does.
    levels = location_levels(locations.values(), get_plugin_config('netbox_spatial_lens', 'floor_level_field'))
    named = request.GET.get('colour')
    colouring = registry.resolve(Level.RACKS, named)
    layouts = build_layouts(
        floors,
        colouring,
        racks=racks,
        devices=Device.objects.restrict(request.user, 'view'),
        measure=True,
        user=request.user,
    )
    # The whole page gives way or none of it, so the thumbnails under one toolbar show one colouring.
    colouring, silent_colouring = settle_colouring(
        {floor: layouts[floor.pk] for floor in floors}, colouring, named, user=request.user
    )
    # The site's locations the reader may view; a thumbnail has no card or link, so nothing under them is read.
    areas = build_areas(floors, locations=list(locations), user=request.user, cards=False, placed_racks=layouts)
    cards = [_room(floor, layouts[floor.pk], locations.get(floor.location_id), areas[floor.pk]) for floor in floors]
    return {
        'index': file_cards(cards, locations, levels, within=within.pk if within is not None else None),
        'index_site': site,
        'index_location': within,
        'room_count': len(cards),
        'colouring': colouring,
        'silent_colouring': silent_colouring,
        'colourings': registry.all(Level.RACKS),
        # The honesty rule: a cabinet nobody has placed is named and counted here, rather than
        # being absent from every picture and therefore from the tally too.
        'unplaced': list(racks.filter(lens_placement__isnull=True).order_by('name')),
    }


@register_model_view(Site, 'lens', path='spatial-lens')
class SiteLensView(generic.ObjectView):
    """
    The floors in a site, filed by building and storey.

    The level between the world and a floor. A site is one room often enough that the map used
    to go straight to a floor, which told anyone with several rooms that they had one: the
    other rooms were reachable only from the Floors list, if you knew to look. This names all
    of them, and the racks in the site that stand on none of them.
    """

    queryset = Site.objects.all()
    template_name = 'netbox_spatial_lens/site.html'
    tab = ViewTab(label='Spatial Lens', permission='dcim.view_site', badge=lambda site: Floor.in_site(site).count())

    def get_extra_context(self, request, instance):
        return lens_index(request, instance)


@register_model_view(Location, 'lens', path='spatial-lens')
class LocationLensView(generic.ObjectView):
    """The floors in a building, a storey or a room, filed like the site's own page."""

    queryset = Location.objects.select_related('site')
    template_name = 'netbox_spatial_lens/site.html'
    # No badge: NetBox hands a badge no request, so it could only count floors the reader may not view.
    tab = ViewTab(label='Spatial Lens', permission='dcim.view_location')

    def get_extra_context(self, request, instance):
        return {
            **lens_index(request, instance.site, within=instance),
            'trail': location_trail(instance.parent, user=request.user),
        }


@register_model_view(Rack, 'lens', path='spatial-lens')
class RackLensView(generic.ObjectView):
    """
    The inside of a rack in 3D: the device type images on real boxes at their U positions, and
    every cable through the cable managers.

    Registered as a tab on NetBox's own rack page rather than as a page of this plugin's own.
    A rack is a NetBox object and this is another way of looking at it, so it belongs beside
    the elevation NetBox already draws instead of in a separate part of the menu.
    """

    queryset = Rack.objects.select_related('site', 'location', 'role')
    template_name = 'netbox_spatial_lens/rack.html'
    tab = ViewTab(label='Spatial Lens', permission='dcim.view_rack')

    def get_extra_context(self, request, instance):
        elevation = build_elevation(instance, devices_queryset=Device.objects.restrict(request.user, 'view'))
        devices = elevation.devices

        # How the devices are coloured, chosen in the URL so a coloured rack is a link
        # somebody can send. An unknown name falls back rather than failing, the same way an
        # unknown floor colouring does.
        colourings = registry.all(Level.DEVICES)
        colouring = registry.resolve(Level.DEVICES, request.GET.get('colour'))
        # Custom fields offered as filters, like tags.
        filters = field_filters((m.device for m in devices), Device)
        for mounted in devices:
            mounted.field_cells = cells_for(filters, mounted.device)
        if colouring:
            readings = colouring.evaluate(
                [mounted.device for mounted in devices],
                user=request.user,
                scope=instance,
                mounted={mounted.device.pk: mounted for mounted in devices},
            )
            for mounted in devices:
                mounted.value = readings[mounted.device.pk]
                mounted.colour = mounted.value.colour
                mounted.band = mounted.value.band
        placement = RackPlacement.objects.filter(rack=instance).select_related('floor', 'floor__location').first()
        # Each device's own cabling, rendered up front so selecting one costs no request, the
        # same way the allocation panel works. A run is listed under both of its ends, because
        # "what is this device cabled to" is the question at either end of the wire.
        runs_by_device = {}
        for run in elevation.runs:
            runs_by_device.setdefault(run.local_device.pk, []).append(run)
            if run.peer_device is not None and run.peer_device.pk != run.local_device.pk:
                runs_by_device.setdefault(run.peer_device.pk, []).append(run)

        return {
            'elevation': elevation,
            'device_tags': tags_in_use(m.device for m in devices),
            'field_filters': filters,
            'stats': rack_summary(elevation),
            'device_colourings': colourings,
            'device_colouring': colouring,
            'device_legend': colouring.legend(m.value for m in devices) if colouring else [],
            'runs_by_device': [(mounted, runs_by_device.get(mounted.device.pk, [])) for mounted in devices],
            # The way back up to the floor this rack stands on, so the two views are a
            # round trip rather than a one-way link.
            'floor': placement.floor if placement else None,
            # Through the floor the rack stands on, so the strip reads as that floor's own way up.
            'trail': location_trail(
                placement.floor.location if placement else instance.location,
                user=request.user,
                floor=placement.floor if placement else None,
            ),
            'rack_allocation': rack_allocation(elevation),
            'cable_legend': kind_legend(elevation.runs),
            'internal_runs': [r for r in elevation.runs if r.internal],
            'external_runs': [r for r in elevation.runs if not r.internal],
            'rack3d_config': {
                **three_stage_config(),
                'scene': build_scene(elevation).as_json(),
                # The drawing lights and tints its own meshes, so it needs the colours a
                # stylesheet would otherwise have painted: the selection in both themes, and
                # the red reserved units are drawn in.
                'colours': {
                    'highlight': HIGHLIGHT,
                    'highlightDark': HIGHLIGHT_DARK,
                    'reserved': STATUS_COLOURS['red'],
                },
            },
        }


# Left out of a link, so the plainest view has the plainest address.
IP_SPACE_DEFAULTS = {('colour', ColourBy.USAGE.value)}


class IPSpaceView(generic.ObjectListView):
    """The address space: every space as a card, or one space as a heat map in one VRF."""

    queryset = Prefix.objects.all()
    template_name = 'netbox_spatial_lens/ip_space.html'
    overview_template_name = 'netbox_spatial_lens/ip_spaces.html'

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if not is_enabled(BetaFeature.IPAM_HEATMAP):
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get(self, request: HttpRequest) -> HttpResponse:
        try:
            colour_by = ColourBy(request.GET.get('colour', ColourBy.USAGE.value))
        except ValueError:
            colour_by = ColourBy.USAGE
        prefixes = self.queryset
        aggregates = Aggregate.objects.restrict(request.user, 'view')
        # Both make a prefix's usage, so a reader who may not view one is shown no figure rather than a low one.
        counted = request.user.has_perms(['ipam.view_ipaddress', 'ipam.view_iprange'])
        sources = {
            'prefixes': prefixes,
            'addresses': IPAddress.objects.restrict(request.user, 'view') if counted else None,
            'ranges': IPRange.objects.restrict(request.user, 'view') if counted else None,
        }
        try:
            root = netaddr.IPNetwork(request.GET['root']).cidr
        except (KeyError, ValueError, netaddr.AddrFormatError):
            return self.overview(request, aggregates, sources)

        choices = read_vrf_choices(root, prefixes)
        vrf = choose_vrf(choices, request.GET.get('vrf'))
        holdings = read_holdings([root], vrf=vrf, **sources)

        def link(**changes: str) -> str:
            query = {'root': str(root), 'vrf': vrf.key, 'colour': colour_by.value, **changes}
            return '?' + urlencode({k: v for k, v in query.items() if v and (k, v) not in IP_SPACE_DEFAULTS})

        space = build_ip_space(
            root,
            holdings,
            vrf,
            add_url=reverse('ipam:prefix_add') if request.user.has_perm('ipam.add_prefix') else '',
            zoom=lambda network: reverse('plugins:netbox_spatial_lens:ip_space') + link(root=str(network)),
            colour_by=colour_by,
        )
        start, *trail = path_to(root, vrf, aggregates, prefixes) or [None]
        return render(
            request,
            self.template_name,
            {
                'model': Prefix,
                'start': start,
                'start_link': link(root=str(start)) if start else '',
                'trail': [(network, link(root=str(network))) for network in trail],
                'space': space,
                'vrf': vrf,
                'vrf_options': [(choice, link(vrf=choice.key)) for choice in choices],
                'colour_by': colour_by,
                'colour_options': [(c, link(colour=c.value)) for c in ColourBy],
            },
        )

    def overview(self, request: HttpRequest, aggregates: QuerySet, sources: dict[str, QuerySet | None]) -> HttpResponse:
        """Every space as a card with its map, read in the same few queries however many there are."""
        # The spaces hold every prefix between them, so the whole of IPAM is read without naming each space.
        holdings = read_holdings(None, **sources)
        roots = space_roots(list(aggregates.order_by('prefix').values_list('prefix', flat=True)), holdings)
        cards = [
            SpaceCard(
                build_ip_space(
                    root, holdings, choose_vrf(holdings.vrf_choices(root), None), smallest=THUMBNAIL_SMALLEST
                ),
                '?' + urlencode({'root': str(root)}),
            )
            for root in roots
        ]
        return render(
            request,
            self.overview_template_name,
            {'model': Prefix, 'cards': cards, 'space': None},
        )


class WorldView(generic.ObjectListView):
    """
    Sites and the circuits between them.

    Built on ObjectListView so it inherits NetBox's permission handling for sites, rather
    than on a bare view that would have to restate it. The list itself is never rendered;
    the template draws the map instead.

    `self.queryset` is the restricted one: NetBox's permission mixin narrows it in dispatch,
    and it is handed to the builder rather than being ignored in favour of `Site.objects.all()`.
    A user who may see one region gets a map of that region.
    """

    queryset = Site.objects.all()
    template_name = 'netbox_spatial_lens/world.html'

    def get(self, request):
        # An unknown name falls back rather than failing: a shared link carrying a colouring a
        # later release removed should still open the map, which is how the floor behaves too.
        # Resolved once, here, so the map and the toolbar name the same colouring.
        colouring = registry.resolve(Level.SITES, request.GET.get('sites'))
        circuit_colouring = registry.resolve(Level.CIRCUITS, request.GET.get('circuits'))
        world = build_world(
            self.queryset,
            colouring=colouring,
            circuit_colouring=circuit_colouring,
            user=request.user,
            # Restricted like the sites are: the map must not become a way to read circuits a
            # user may not open anywhere else in NetBox.
            circuits=Circuit.objects.restrict(request.user, 'view'),
            racks=Rack.objects.restrict(request.user, 'view'),
            devices=Device.objects.restrict(request.user, 'view'),
            provider_networks=ProviderNetwork.objects.restrict(request.user, 'view'),
        )

        # Where a site marker takes you: its site plan where one plan of the site's own draws
        # buildings the reader may view, its one room where it has one, the site's rooms where
        # it has several, and the site's Spatial Lens tab where it has none, which lists its racks and
        # offers to add a floor. It used to be a dictionary keyed by site, which kept the last
        # floor per site and dropped the rest, and it read `site_id` alone, so a room bound to a
        # location was not in it at all. A site's other rooms were then reachable only from the
        # Floors list.
        rooms = {}
        for floor in Floor.objects.restrict(request.user, 'view').select_related('location'):
            site_id = floor.site_id or (floor.location.site_id if floor.location else None)
            if site_id:
                rooms.setdefault(site_id, []).append(floor)
        drawing_buildings = set(
            LocationPlacement.objects.restrict(request.user, 'view')
            .filter(floor__location__isnull=True, location__in=Location.objects.restrict(request.user, 'view'))
            .filter(fits_its_floor())
            .values_list('floor_id', flat=True)
        )
        for node in world.nodes:
            floors = rooms.get(node.object_id) if node.kind == 'site' else None
            if not floors:
                continue
            site_plans = [floor for floor in floors if floor.pk in drawing_buildings]
            if len(site_plans) == 1:
                node.url, node.action = site_plans[0].get_absolute_url(), 'Open the site plan'
            elif len(floors) == 1:
                node.url, node.action = floors[0].get_absolute_url(), 'Open the floor'
            else:
                node.url, node.action = reverse('dcim:site_lens', args=[node.object_id]), 'Open the rooms'

        return render(
            request,
            self.template_name,
            {
                'world': world,
                'model': Site,
                'colouring': colouring,
                'colourings': registry.all(Level.SITES),
                'circuit_colouring': circuit_colouring,
                'circuit_colourings': registry.all(Level.CIRCUITS),
                # Handed to the page as data rather than baked into the script, so a
                # deployment can point at its own tile server or its own copy of MapLibre.
                #
                # Rendered with `json_script` rather than dumped and marked safe. `json.dumps`
                # does not escape "<", so a site, tenant, provider or circuit whose name holds
                # a closing script tag would end the tag early and put the rest of its name on
                # the page as markup.
                'map_config': {
                    'tileUrl': get_plugin_config('netbox_spatial_lens', 'map_tile_url'),
                    'attribution': get_plugin_config('netbox_spatial_lens', 'map_attribution'),
                    'mapCss': get_plugin_config('netbox_spatial_lens', 'map_css'),
                    'mapJs': get_plugin_config('netbox_spatial_lens', 'map_js'),
                    'glyphs': get_plugin_config('netbox_spatial_lens', 'map_glyphs'),
                    # The map draws its own lines, so it needs the palette too rather
                    # than a fourth copy of the same hex values.
                    'colours': {
                        'highlight': HIGHLIGHT,
                        # The map draws its own labels now, so it needs the two colours a
                        # name is made of as well as the ones the marks wear.
                        'label': LABEL,
                        'halo': LABEL_HALO,
                        # The same three for the dark theme, which the script picks when the
                        # page is dark.
                        'dark': {'highlight': HIGHLIGHT_DARK, 'label': LABEL_DARK, 'halo': LABEL_HALO_DARK},
                    },
                    'nodes': [
                        {
                            'key': n.key,
                            'label': n.label,
                            'kind': n.kind,
                            'lat': n.lat,
                            'lon': n.lon,
                            'radius': n.radius,
                            'colour': n.colour,
                            'band': n.band,
                            'detail': n.detail,
                            'url': n.url,
                            'action': n.action,
                            'status': n.status,
                            'facts': n.facts,
                            'links': n.link_count,
                        }
                        for n in world.nodes
                        if n.lat is not None and n.lon is not None
                    ],
                    'links': [
                        {
                            'id': link.circuit.pk,
                            'a': link.a.key,
                            'z': link.z.key,
                            'width': link.width,
                            'label': link.label,
                            'colour': link.colour,
                            'band': link.band,
                            'url': link.circuit.get_absolute_url(),
                            'cid': link.circuit.cid,
                            'status': link.circuit.get_status_display(),
                            'facts': link.facts,
                        }
                        for link in world.links
                        if link.a.lat is not None and link.z.lat is not None
                    ],
                },
            },
        )


class TraceView(LoginRequiredMixin, View):
    """
    The full path leaving one termination, as JSON.

    Fetched on demand rather than rendered with the rack. A rack of forty switches has
    hundreds of connected ports, and tracing every one to draw a page nobody has clicked on
    yet would cost far more than the answer is worth.

    It reads only what the caller may see. The starting termination is looked up with the
    caller's permissions, so one they may not view answers 404 like a missing one, and every
    object along the path is named only if they may view it.
    """

    def get(self, request, termination_type, termination_id):
        if not request.user.has_perm('dcim.view_cable'):
            return JsonResponse({'detail': 'Permission denied.'}, status=403)

        trace = trace_from(termination_type, termination_id, user=request.user)
        if trace is None:
            return JsonResponse({'detail': 'No such termination.'}, status=404)

        return JsonResponse(
            {
                'origin': {'label': trace.origin_label, 'device': trace.origin_device},
                'complete': trace.complete,
                'reaches': trace.reaches,
                'hops': [
                    {
                        'index': hop.index,
                        'from': {'label': hop.from_label, 'device': hop.from_device},
                        'to': {'label': hop.to_label, 'device': hop.to_device},
                        'cable': {'label': hop.cable_label, 'id': hop.cable_id},
                        'device_id': hop.device_id,
                        'rack_id': hop.rack_id,
                        'rack': hop.rack_label,
                        'kind': hop.kind,
                    }
                    for hop in trace.hops
                ],
            }
        )


class RackPlacementBulkImportView(generic.BulkImportView):
    queryset = RackPlacement.objects.all()
    model_form = forms.RackPlacementImportForm


class RackPlacementBulkEditView(generic.BulkEditView):
    queryset = RackPlacement.objects.select_related('floor', 'rack')
    filterset = filtersets.RackPlacementFilterSet
    table = tables.RackPlacementTable
    form = forms.RackPlacementBulkEditForm


class RackPlacementBulkDeleteView(generic.BulkDeleteView):
    queryset = RackPlacement.objects.select_related('floor', 'rack')
    filterset = filtersets.RackPlacementFilterSet
    table = tables.RackPlacementTable


class FloorLayerListView(generic.ObjectListView):
    queryset = FloorLayer.objects.select_related('floor')
    table = tables.FloorLayerTable
    filterset = filtersets.FloorLayerFilterSet
    filterset_form = forms.FloorLayerFilterForm


@register_model_view(FloorLayer, 'edit')
class FloorLayerEditView(generic.ObjectEditView):
    queryset = FloorLayer.objects.all()
    form = forms.FloorLayerForm
    template_name = 'netbox_spatial_lens/floorlayer_edit.html'

    def get_extra_context(self, request, instance):
        base = get_plugin_config('netbox_spatial_lens', 'pdfjs_base') or ''
        if base and not base.endswith('/'):
            base = f'{base}/'
        return {'upload_config': {'pdfjsBase': base}}


@register_model_view(FloorLayer, 'delete')
class FloorLayerDeleteView(generic.ObjectDeleteView):
    queryset = FloorLayer.objects.all()


class FloorLayerBulkImportView(generic.BulkImportView):
    queryset = FloorLayer.objects.all()
    model_form = forms.FloorLayerImportForm


class FloorLayerBulkEditView(generic.BulkEditView):
    queryset = FloorLayer.objects.select_related('floor')
    filterset = filtersets.FloorLayerFilterSet
    table = tables.FloorLayerTable
    form = forms.FloorLayerBulkEditForm


class FloorLayerBulkDeleteView(generic.BulkDeleteView):
    queryset = FloorLayer.objects.select_related('floor')
    filterset = filtersets.FloorLayerFilterSet
    table = tables.FloorLayerTable


class LocationPlacementListView(generic.ObjectListView):
    queryset = LocationPlacement.objects.select_related('floor', 'location', 'location__site')
    # No bulk edit: an outline describes one location, so none is worth setting across several.
    actions = (AddObject, BulkExport, BulkDelete)
    table = tables.LocationPlacementTable
    filterset = filtersets.LocationPlacementFilterSet
    filterset_form = forms.LocationPlacementFilterForm


@register_model_view(LocationPlacement, 'edit')
class LocationPlacementEditView(generic.ObjectEditView):
    queryset = LocationPlacement.objects.all()
    form = forms.LocationPlacementForm


@register_model_view(LocationPlacement, 'delete')
class LocationPlacementDeleteView(generic.ObjectDeleteView):
    queryset = LocationPlacement.objects.all()


class LocationPlacementBulkDeleteView(generic.BulkDeleteView):
    queryset = LocationPlacement.objects.select_related('floor', 'location')
    filterset = filtersets.LocationPlacementFilterSet
    table = tables.LocationPlacementTable
