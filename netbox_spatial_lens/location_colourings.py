"""
The colourings of the locations drawn on a floor, by the racks in each and in every location under
it, so a building reads the space and power of all its storeys together; and which of them the
areas of a floor wear.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from netbox_spatial_lens.colouring import (
    NO_DATA_COLOUR,
    UTILISATION,
    Colouring,
    Context,
    Level,
    Reading,
    builtin,
    by_name,
    registry,
)
from netbox_spatial_lens.palette import STATUS_COLOURS
from netbox_spatial_lens.rack_colourings import floor_power_utilisation, floor_space_utilisation

if TYPE_CHECKING:  # pragma: no cover
    from netbox_spatial_lens.geometry import PlacedArea, PlacedRack
    from netbox_spatial_lens.models import Floor

__all__ = (
    'areas_lead',
    'colour_areas',
)


def areas_lead(placed: Sequence['PlacedRack'], areas: Sequence['PlacedArea']) -> bool:
    """Whether a floor's colourings colour its areas: a plan of a site or of a building, with areas and no racks."""
    return bool(areas) and not placed


def colour_areas(
    areas: Sequence['PlacedArea'],
    placed: Sequence['PlacedRack'],
    shown: Colouring | None,
    named: str | None,
    scope: 'Floor | None' = None,
    user=None,
) -> tuple[Colouring | None, Colouring | None]:
    """
    Colour the areas of the floor `scope` as its page does, and return the colouring they wear and
    the one that gave way to it, or None for either.

    Among racks an area wears the location colouring named like `shown`, the racks' own, where there
    is one, in its outline only. Where the areas lead they wear the one `named`, else the default,
    filled, and a default with no reading for any area gives way to the first that has one, as the
    racks' default does.
    """
    if not areas:
        return None, None
    leads = areas_lead(placed, areas)
    if leads:
        worn = registry.resolve(Level.LOCATIONS, named)
    else:
        worn = registry.get(Level.LOCATIONS, shown.name) if shown else None
    if worn is None:
        return None, None
    readings, gave_way = _read(areas, worn, scope, user), None
    if leads and registry.get(Level.LOCATIONS, named) is None and not any(r.has_data for r in readings.values()):
        for other in registry.all(Level.LOCATIONS):
            if other is worn:
                continue
            found = _read(areas, other, scope, user)
            if any(r.has_data for r in found.values()):
                worn, gave_way, readings = other, worn, found
                break
    for area in areas:
        area.value = readings[area.location.pk]
        area.filled = leads
        # The reading's own lines first, as a rack's card shows them.
        area.facts = [*area.value.facts, *area.facts]
    return worn, gave_way


def _read(areas: Sequence['PlacedArea'], colouring: Colouring, scope, user) -> dict[int, Reading]:
    """The readings of `colouring` for the locations of `areas`, by location id."""
    return colouring.evaluate(
        [area.location for area in areas],
        scope=scope,
        user=user,
        racks={area.location.pk: area.racks for area in areas},
    )


def _every_rack(context: Context) -> list:
    """The racks under all the locations at once, each once, so a walk over them is one walk."""
    seen = {}
    for racks in context.racks.values():
        for rack in racks:
            seen.setdefault(rack.pk, rack)
    return list(seen.values())


def _summed(locations: Sequence, context: Context, per_rack: dict) -> dict[int, tuple[float, float]]:
    """Each location's two sums over its racks, for the locations with any rack measured."""
    sums = {}
    for location in locations:
        measured = [per_rack[rack.pk] for rack in context.racks.get(location.pk, ()) if rack.pk in per_rack]
        if measured:
            sums[location.pk] = (sum(a for a, _ in measured), sum(b for _, b in measured))
    return sums


@builtin(
    Level.LOCATIONS,
    'space',
    label='Space',
    description='How much of the racks in each location is filled.',
    bands=UTILISATION,
)
def space(locations: Sequence, context: Context) -> dict[int, Reading]:
    """
    Occupied U against total U, over every rack under the location.

    No rack of a known height is no data, not empty: no racks recorded and empty racks are different answers.
    """
    readings = {}
    for location_id, (used, total) in _summed(
        locations, context, floor_space_utilisation(_every_rack(context))
    ).items():
        if not total:
            continue
        percent = used / total * 100
        readings[location_id] = UTILISATION.reading(
            percent, f'{percent:.0f}% used, {total - used:g}U free of {total:g}'
        )
    return readings


@builtin(
    Level.LOCATIONS,
    'power',
    label='Power',
    description='How close the racks in each location are to the capacity of their feeds.',
    bands=UTILISATION,
)
def power(locations: Sequence, context: Context) -> dict[int, Reading]:
    """Allocated draw against feed capacity, over every rack under the location with a feed recorded."""
    readings = {}
    for location_id, (allocated, capacity) in _summed(
        locations, context, floor_power_utilisation(_every_rack(context))
    ).items():
        if not capacity:
            continue
        percent = allocated / capacity * 100
        readings[location_id] = UTILISATION.reading(percent, f'{percent:.0f}% of {capacity / 1000:g} kW')
    return readings


@builtin(Level.LOCATIONS, 'status', label='Status', description='What is live, planned or being retired.')
def status(locations: Sequence, context: Context) -> dict[int, Reading]:
    """The location's own status, in the colour NetBox gives it."""
    return {
        location.pk: Reading(
            location.get_status_display(),
            colour=STATUS_COLOURS.get(location.get_status_color(), NO_DATA_COLOUR),
        )
        for location in locations
        if location.status
    }


@builtin(Level.LOCATIONS, 'tenant', label='Tenant', description='Who each location belongs to.')
def tenant(locations: Sequence, context: Context) -> dict[int, Reading]:
    """Who each location belongs to."""
    return by_name(locations, 'tenant')
