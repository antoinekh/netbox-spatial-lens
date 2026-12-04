"""
Turning the locations drawn on floors into areas to draw.

An area is a location: a building on a site plan, a storey on a building's section, a room on a
storey's plan. What it holds is everything in it and in the locations under it, so the racks of
a building are those of its storeys and their rooms. That is read here for every area of every
floor at once: the location tree in one query, the racks in one, and the floors a click may open
in one, so a site plan with nine buildings costs what one with a single building does.
"""

from collections.abc import Iterable, Sequence

from dcim.models import Location, Rack
from django.urls import reverse

from netbox_spatial_lens.colouring import NO_READING
from netbox_spatial_lens.geometry import PlacedArea
from netbox_spatial_lens.models import Floor, LocationPlacement
from netbox_spatial_lens.rack_colourings import floor_power_utilisation, floor_space_utilisation

__all__ = (
    'build_areas',
    'colour_areas',
    'placeable_locations',
    'racks_under',
)


def _descendants(locations: Iterable) -> dict[int, set[int]]:
    """
    Each location's id and the ids of every location under it, from one read of the tree.
    """
    locations = list(locations)
    parents = dict(
        Location.objects.filter(site__in={location.site_id for location in locations})
        .order_by()
        .values_list('pk', 'parent_id')
    )
    wanted = {location.pk for location in locations}
    under: dict[int, set[int]] = {pk: {pk} for pk in wanted}
    for pk in parents:
        ancestor = parents[pk]
        while ancestor is not None:
            if ancestor in wanted:
                under[ancestor].add(pk)
            ancestor = parents.get(ancestor)
    return under


def racks_under(locations: Iterable, racks=None) -> dict[int, list]:
    """
    The racks in each location and in every location under it, by location id.

    `racks` is the set the reader may see; every rack when None, as from a shell. The racks are
    read once for all the locations, with what the colourings of a rack read loaded.
    """
    under = _descendants(locations)
    every = set().union(*under.values()) if under else set()
    base = Rack.objects.all() if racks is None else racks
    found = list(base.filter(location_id__in=every).select_related('role', 'tenant', 'location'))
    result: dict[int, list] = {pk: [] for pk in under}
    for pk, inside in under.items():
        result[pk] = [rack for rack in found if rack.location_id in inside]
    return result


def build_areas(
    floors: Sequence, colouring, racks=None, locations=None, measure=False, user=None
) -> dict[int, list[PlacedArea]]:
    """
    The areas of several floors, keyed by floor id, coloured by `colouring`.

    `racks` and `locations` are what the reader may see, and `user` the reader: a placement or a
    location they may not view is not drawn, and the racks counted in an area are only those they
    may open. `colouring` is of the
    locations level, or None for areas drawn without one, as in the editor; it is handed the
    areas of one floor at a time, with the racks under each.

    `measure` walks space and power once over the racks under every area of every floor before
    the colouring runs, as `build_layouts` does, so a page of many plans pays for one walk.
    """
    floors = list(floors)
    placements = LocationPlacement.objects.filter(floor__in=floors).select_related('location', 'location__tenant')
    # The outline is the plugin's own object, and a reader may be allowed the location but not it.
    if user is not None:
        placements = placements.restrict(user, 'view')
    if locations is not None:
        placements = placements.filter(location__in=locations)
    placements = list(placements)
    by_floor: dict[int, list] = {floor.pk: [] for floor in floors}
    if not placements:
        return by_floor

    placed_locations = {placement.location.pk: placement.location for placement in placements}
    contents = racks_under(placed_locations.values(), racks)

    # A click leads inside: to the floor drawn of the location where there is exactly one, and to
    # its own tab, which files every floor under it, where there are several or none.
    drawn: dict[int, list] = {}
    plans = Floor.objects.all() if user is None else Floor.objects.restrict(user, 'view')
    for floor in plans.filter(location__in=placed_locations).only('pk', 'location_id'):
        drawn.setdefault(floor.location_id, []).append(floor)

    for placement in placements:
        location = placement.location
        opens = drawn.get(location.pk, [])
        url = opens[0].get_absolute_url() if len(opens) == 1 else reverse('dcim:location_lens', args=[location.pk])
        by_floor[placement.floor_id].append(
            PlacedArea(
                placement=placement,
                location=location,
                points=placement.points,
                value=NO_READING,
                url=url,
                area_facts=_area_facts(location, contents[location.pk], len(opens)),
                racks=contents[location.pk],
            )
        )

    if colouring and measure:
        every = list({rack.pk: rack for inside in contents.values() for rack in inside}.values())
        floor_space_utilisation(every)
        floor_power_utilisation(every)
    if colouring:
        scopes = {floor.pk: floor for floor in floors}
        for floor_id, areas in by_floor.items():
            colour_areas(areas, colouring, scope=scopes[floor_id], user=user)
    return by_floor


def colour_areas(areas: Sequence[PlacedArea], colouring, scope=None, user=None) -> None:
    """
    Colour the areas of one floor, `scope`, by `colouring`, in place.
    """
    if not areas:
        return
    readings = colouring.evaluate(
        [area.location for area in areas],
        scope=scope,
        user=user,
        racks={area.location.pk: area.racks for area in areas},
    )
    for area in areas:
        area.value = readings[area.location.pk]
        area.band = area.value.band


def _area_facts(location, racks: list, floor_count: int) -> list[tuple[str, str]]:
    """What the hover card lists of a location: only what is recorded."""
    facts = [('Racks', str(len(racks)))]
    if floor_count:
        facts.append(('Floors', str(floor_count)))
    if location.tenant:
        facts.append(('Tenant', str(location.tenant)))
    if location.facility:
        facts.append(('Facility', location.facility))
    return facts


def placeable_locations(floor, locations=None, placed=()):
    """
    The locations the editor offers to put on a floor: the next level down, not yet on it.

    The buildings of a site for a plan of the site, the storeys of a building for its section, the
    rooms of a storey for its plan. A location further down may still be placed through the API or
    the form; the editor offers one level so the list stays short on a site of a thousand rooms.
    """
    base = Location.objects.all() if locations is None else locations
    if floor.location_id:
        offered = base.filter(parent_id=floor.location_id)
    elif floor.site_id:
        offered = base.filter(site_id=floor.site_id, parent__isnull=True)
    else:
        return base.none()
    return offered.exclude(pk__in=list(placed)).order_by('name')
