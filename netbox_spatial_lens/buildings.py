"""
A site as buildings and storeys, read from its location tree.

NetBox has no type on a location and no number on a storey. An estate is still usually filed
the same way, site > building > storey > room, so that is how the tree is read: a root location
is a building, the level under it a storey, and anything deeper a room on that storey. A floor is
filed where it is bound: to the site, as a plan of the whole site; to a building, as a plan of
the building, such as its section; and to a storey or a room, under that storey.

Where a storey stands in its building comes from its name, because that is all there is to go
on: "1.UG", "EG" and "14.OG", "N-1" and "N08", "P-1" and "PT". A name that says nothing, such as
"ZW" or "Unknown Floor", has no level and is listed after the storeys that have one. The
`storey_custom_field` setting names a number field on the location that wins over the name, for
the storeys whose names cannot be read.

Nothing here touches the database: it is handed the floors and the locations the reader may see,
so the rules test without one.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from netbox.plugins import get_plugin_config

from netbox_spatial_lens.geometry import natural_key

__all__ = (
    'TOP_STOREY',
    'Building',
    'SiteIndex',
    'Storey',
    'group_floors',
    'storey_level',
)

# Where a roof storey sorts: above any storey with a number, whatever the building's height.
TOP_STOREY = 999.0

# Each rule is a pattern matched at the start of the name, case-folded, and what it makes of the
# match. The first that matches wins, so the numbered forms come before the bare words they start
# with: "1.UG" before "UG".
_RULES = (
    # German: 1.OG, 1. OG, 14.OG; 1.UG; and the bare words.
    (r'(\d+)\s*\.?\s*og\b', lambda m: float(m[1])),
    (r'(\d+)\s*\.?\s*ug\b', lambda m: -float(m[1])),
    (r'(eg|erdgeschoss|pt|ground|g)\b', lambda m: 0.0),
    (r'(og|obergeschoss)\b', lambda m: 1.0),
    (r'(ug|untergeschoss)\b', lambda m: -1.0),
    (r'(dg|dachgeschoss)\b', lambda m: TOP_STOREY),
    # French: the two halves of a split ground floor, then the ground floor, 1er, 2ème, 3e.
    (r'rez-de-chauss[ée]e\s+inf', lambda m: -0.25),
    (r'rez-de-chauss[ée]e\s+sup', lambda m: 0.25),
    (r'rez\b', lambda m: 0.0),
    (r'(\d+)\s*(?:er|ère|ere|ème|eme|e)\b', lambda m: float(m[1])),
    # Numbered levels: N-1 and N08 (niveau), P-1 and P1.5 (piano), Floor 2, Level 3, L2.
    (r'(?:n|niveau|p|piano|floor|level|l|etage|étage)\s*(-?\d+(?:\.\d+)?)$', lambda m: float(m[1])),
    # A bare number.
    (r'(-?\d+)$', lambda m: float(m[1])),
)
_COMPILED = tuple((re.compile(pattern, re.IGNORECASE), level) for pattern, level in _RULES)


def storey_level(name: str) -> float | None:
    """
    The level a storey's name gives it, 0 for the ground floor, or None when the name says none.
    """
    text = (name or '').strip().casefold()
    for pattern, level in _COMPILED:
        if match := pattern.match(text):
            return level(match)
    return None


def _level_of(location) -> float | None:
    """
    The level of a storey: the custom field the settings name, if it holds a number, else the name.
    """
    field_name = get_plugin_config('netbox_spatial_lens', 'storey_custom_field')
    if field_name:
        value = (getattr(location, 'custom_field_data', None) or {}).get(field_name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return storey_level(location.name)


@dataclass
class Storey:
    """One storey of a building, and the floors filed under it: its own plan and its rooms'."""

    location: object
    level: float | None
    floors: list = field(default_factory=list)


@dataclass
class Building:
    """
    One building and its storeys, the top storey first.

    `location` is None for the storeys of a site that files them with no building above them.
    `plans` are the floors bound to the building itself: its site plan, its section.
    """

    location: object | None
    plans: list = field(default_factory=list)
    storeys: list[Storey] = field(default_factory=list)


@dataclass
class SiteIndex:
    """
    The floors of a site, filed by building and storey.

    `plans` are the floors bound to the site itself. `loose` are floors whose location, or a
    location above it, the reader may not see, so nothing can name where they are, and they are
    listed rather than dropped.
    """

    plans: list = field(default_factory=list)
    buildings: list[Building] = field(default_factory=list)
    loose: list = field(default_factory=list)


def _chain(location, locations: Mapping[int, object]) -> list | None:
    """
    The location and its ancestors, the root first, or None when an ancestor is not in `locations`.
    """
    chain = [location]
    while chain[0].parent_id is not None:
        parent = locations.get(chain[0].parent_id)
        if parent is None:
            return None
        chain.insert(0, parent)
    return chain


def group_floors(floors: Iterable, locations: Mapping[int, object]) -> SiteIndex:
    """
    File each floor under the site, a building or a storey.

    `locations` is every location of the site the reader may see, by id, each with its
    `parent_id`. A floor's location must be among them for it to be filed.
    """
    index = SiteIndex()
    buildings: dict[int | None, Building] = {}
    storeys: dict[int, Storey] = {}

    def building_of(location) -> Building:
        key = location.pk if location is not None else None
        if key not in buildings:
            buildings[key] = Building(location=location)
        return buildings[key]

    def storey_of(building: Building, location) -> Storey:
        if location.pk not in storeys:
            storeys[location.pk] = Storey(location=location, level=_level_of(location))
            building.storeys.append(storeys[location.pk])
        return storeys[location.pk]

    for floor in floors:
        if floor.location_id is None:
            index.plans.append(floor)
            continue
        location = locations.get(floor.location_id)
        chain = _chain(location, locations) if location is not None else None
        if chain is None:
            index.loose.append(floor)
            continue
        root = chain[0]
        # A site that files its storeys at the top, with no building above them.
        if storey_level(root.name) is not None:
            storey_of(building_of(None), root).floors.append(floor)
        elif len(chain) == 1:
            building_of(root).plans.append(floor)
        else:
            storey_of(building_of(root), chain[1]).floors.append(floor)

    for building in buildings.values():
        building.storeys.sort(key=_storey_order)
    index.buildings = sorted(
        buildings.values(),
        # The storeys of no building first, then the buildings by name.
        key=lambda b: (b.location is not None, natural_key(b.location.name if b.location else '')),
    )
    return index


def _storey_order(storey: Storey) -> tuple:
    """The top storey first, then the storeys with no level; a tie by name."""
    unknown = storey.level is None
    return (unknown, 0.0 if unknown else -storey.level, natural_key(storey.location.name))
