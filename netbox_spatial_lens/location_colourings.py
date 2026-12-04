"""
The colourings of the locations drawn on a floor: the buildings of a site plan, the storeys of a
section.

A location is coloured by what is in it: the racks in it and in every location under it, so a
building reads the space and the power of all its storeys together. The racks come in the
context, read once for every area on the floor, and space and power are walked once over all of
them, whatever the number of areas.
"""

from collections.abc import Sequence

from netbox_spatial_lens.colouring import NO_DATA_COLOUR, UTILISATION, Context, Level, Reading, builtin, by_name
from netbox_spatial_lens.palette import STATUS_COLOURS
from netbox_spatial_lens.rack_colourings import floor_power_utilisation, floor_space_utilisation

__all__ = ()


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
    Occupied U against total U, over every rack in the location and the locations under it.

    A location with no rack of a known height is no data, not empty: a storey with no racks
    recorded and a storey with empty racks are different answers.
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
    """
    Allocated draw against feed capacity, over every rack in the location with a feed recorded.
    """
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
    """
    The location's own status, in the colour NetBox gives it.
    """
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
    """
    Who each location belongs to.
    """
    return by_name(locations, 'tenant')
