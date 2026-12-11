"""
The locations drawn on floors, as areas to draw.

An area holds everything in its location and under it, so a building's racks and floors are those
of its storeys and rooms. All areas of all floors are read at once, one query per kind of object.
"""

from collections import Counter
from collections.abc import Iterable, Sequence

from dcim.models import Location, Rack
from django.urls import reverse

from netbox_spatial_lens.area_labels import place_area_labels
from netbox_spatial_lens.geometry import MAX_OUTLINE_CORNERS, PlacedArea, PlacedRack, floor_viewport
from netbox_spatial_lens.models import Floor, LocationPlacement

__all__ = (
    'build_areas',
    'editor_config',
    'placeable_locations',
    'racks_under',
)


def _descendants(locations: Iterable) -> dict[int, set[int]]:
    """Each location's id and the ids of every location under it, from one read of the tree."""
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


def _count_under(under: dict[int, set[int]], location_ids: Iterable[int]) -> dict[int, int]:
    """How many of the things in `location_ids` are in each location and every location under it."""
    found = Counter(location_ids)
    return {pk: sum(found[inside] for inside in every) for pk, every in under.items()}


def build_areas(
    floors: Sequence, racks=None, locations=None, user=None, cards=True, placed_racks=None
) -> dict[int, list[PlacedArea]]:
    """
    The areas of several floors, by floor id.

    `racks`, `locations` and `user` are what the reader may see, and nothing else is drawn or counted.
    `cards` reads what an area's hover card lists and where a click on it leads, which a thumbnail
    with neither does without.
    `placed_racks` are the racks drawn on each floor, by floor id, which the names keep off; an area
    shares their `Rack` objects, so what a colouring measured on them is not read again.
    """
    floors = list(floors)
    placements = LocationPlacement.objects.filter(floor__in=floors).select_related('location', 'location__tenant')
    # The outline is the plugin's own object, and a reader may be allowed the location but not it.
    if user is not None:
        placements = placements.restrict(user, 'view')
    if locations is not None:
        placements = placements.filter(location__in=locations)
    by_floor: dict[int, list] = {floor.pk: [] for floor in floors}
    placements = list(placements)
    if not cards:
        for placement in placements:
            by_floor[placement.floor_id].append(PlacedArea(placement=placement))
        return _name_areas(floors, by_floor, placed_racks)
    if not placements:
        return by_floor

    under = _descendants({placement.location for placement in placements})
    every = set().union(*under.values())
    # Read whole, since a colouring of the areas reads them; counting them instead costs as many queries.
    drawn = [placed.rack for on_floor in (placed_racks or {}).values() for placed in on_floor]
    contents = _racks_in(under, racks, drawn)
    plans = Floor.objects.all() if user is None else Floor.objects.restrict(user, 'view')
    plans = list(plans.filter(location_id__in=every).only('pk', 'location_id'))
    floor_count = _count_under(under, (plan.location_id for plan in plans))
    own: dict[int, list] = {}
    for plan in plans:
        own.setdefault(plan.location_id, []).append(plan)

    for placement in placements:
        location = placement.location
        # A click leads inside: to the floor drawn of the location where there is exactly one, and
        # to its own tab, which files every floor under it, where there are several or none.
        drawn = own.get(location.pk, [])
        url = drawn[0].get_absolute_url() if len(drawn) == 1 else reverse('dcim:location_lens', args=[location.pk])
        by_floor[placement.floor_id].append(
            PlacedArea(
                placement=placement,
                url=url,
                facts=_area_facts(location, len(contents[location.pk]), floor_count[location.pk]),
                racks=contents[location.pk],
            )
        )
    return _name_areas(floors, by_floor, placed_racks)


def _name_areas(
    floors: Sequence, by_floor: dict[int, list[PlacedArea]], placed_racks: dict[int, list[PlacedRack]] | None
) -> dict[int, list[PlacedArea]]:
    """Place the name of every area on its floor, clear of the racks drawn there, and hand `by_floor` back."""
    for floor in floors:
        drawn_racks = (placed_racks or {}).get(floor.pk, ())
        place_area_labels(by_floor[floor.pk], floor_viewport(floor), [rack.box for rack in drawn_racks])
    return by_floor


def _area_facts(location, rack_count: int, floor_count: int) -> list[tuple[str, str]]:
    """What the hover card lists of a location: only what is recorded."""
    facts = [('Racks', str(rack_count))]
    if floor_count:
        facts.append(('Floors', str(floor_count)))
    if location.tenant:
        facts.append(('Tenant', str(location.tenant)))
    if location.facility:
        facts.append(('Facility', location.facility))
    return facts


def placeable_locations(floor, locations=None):
    """
    The next level down not on the floor yet: a site's buildings, a building's storeys, a storey's rooms.

    One level, so the list stays short on a site of a thousand rooms; the API places any location.
    """
    base = Location.objects.all() if locations is None else locations
    if floor.location_id:
        offered = base.filter(parent_id=floor.location_id)
    elif floor.site_id:
        offered = base.filter(site_id=floor.site_id, parent__isnull=True)
    else:
        return base.none()
    # Every placement on the floor, those the reader may not see too: a location is placed once.
    return offered.exclude(lens_placements__floor=floor).order_by('name')


def editor_config(floor, user) -> dict:
    """What the area editor's script is told: where to save, what it may do, and the outline rules."""
    return {
        'floorId': floor.pk,
        'placementsUrl': reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list'),
        'canAdd': user.has_perm('netbox_spatial_lens.add_locationplacement'),
        'canDelete': user.has_perm('netbox_spatial_lens.delete_locationplacement'),
        'maxCorners': MAX_OUTLINE_CORNERS,
        # A new area is a sixth of the floor's smaller side, at least a metre, and never wider than the floor.
        'side': min(max(100, min(floor.width_cm, floor.depth_cm) / 6), floor.width_cm, floor.depth_cm),
    }


def _racks_in(under: dict[int, set[int]], racks=None, drawn: Sequence[Rack] = ()) -> dict[int, list[Rack]]:
    """
    The racks in each location and every location under it, by location id, with what `context.racks` promises.

    `drawn` are racks already read with role, tenant and location, such as those of the floor's layout:
    they are taken as they are, and only the others are read.
    """
    every = set().union(*under.values()) if under else set()
    drawn = [rack for rack in drawn if rack.location_id in every]
    read = (
        (Rack.objects.all() if racks is None else racks)
        .filter(location_id__in=every)
        .exclude(pk__in=[rack.pk for rack in drawn])
        .select_related('role', 'tenant', 'location')
    )
    by_location: dict[int, list[Rack]] = {}
    for rack in (*drawn, *read):
        by_location.setdefault(rack.location_id, []).append(rack)
    return {pk: [rack for inside in within for rack in by_location.get(inside, ())] for pk, within in under.items()}


def racks_under(locations: Iterable, racks=None) -> dict[int, list[Rack]]:
    """The racks in each location and every location under it, by location id; `racks` is what the reader may see."""
    return _racks_in(_descendants(locations), racks)
