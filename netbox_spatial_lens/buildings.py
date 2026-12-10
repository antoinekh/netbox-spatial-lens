"""
A site as buildings and storeys, read from the floor levels of its locations.

NetBox has no type on a location, so the plugin reads none into the depth of the tree: a storey is
a location with a floor level, in the custom field the `floor_level_field` setting names, and its
building is the root location above it. A site that gives no location a level keeps one grid.

Nothing here touches the database, so the rules test without one.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

from netbox_spatial_lens.geometry import FloorViewport, PlacedArea, PlacedRack, natural_key
from netbox_spatial_lens.stats import Stat

if TYPE_CHECKING:  # pragma: no cover
    from dcim.models import Location

    from netbox_spatial_lens.models import Floor, FloorLayer

__all__ = (
    'Building',
    'Group',
    'RoomCard',
    'SiteIndex',
    'Storey',
    'file_cards',
    'location_levels',
)


@dataclass
class RoomCard:
    """One floor as a card: its figures and its thumbnail; `location` is the floor's, if the reader may view it."""

    floor: 'Floor'
    location: 'Location | None'
    view: FloorViewport
    x_ticks: list[tuple[float, str]]
    y_ticks: list[tuple[float, str]]
    placed: list[PlacedRack]
    areas: list[PlacedArea]
    layers: list['FloorLayer']
    stats: list[Stat]


@dataclass
class Storey:
    """One storey of a building, and the cards filed under it: its own plans and its rooms'."""

    location: 'Location'
    level: Decimal
    cards: list[RoomCard] = field(default_factory=list)


@dataclass
class Group:
    """A run of cards under one storey's heading, or under none; `scope` is the location the cards are read in."""

    storey: Storey | None
    scope: 'Location | None'
    cards: list[RoomCard] = field(default_factory=list)


@dataclass
class Building:
    """One building, its own plans (such as its section) and its storeys; `location` is None for no building."""

    location: 'Location | None'
    plans: list[RoomCard] = field(default_factory=list)
    storeys: list[Storey] = field(default_factory=list)
    headed: bool = False
    groups: list[Group] = field(default_factory=list)


@dataclass
class SiteIndex:
    """The cards of a site: its own plans, its buildings, and `loose` cards no visible location can name."""

    plans: list[RoomCard] = field(default_factory=list)
    buildings: list[Building] = field(default_factory=list)
    loose: list[RoomCard] = field(default_factory=list)

    @property
    def plans_headed(self) -> bool:
        """Whether the site's plans get a heading: only above a building's, or it would head storeys of no building."""
        return any(building.headed for building in self.buildings)


def location_levels(locations: Iterable['Location'], field_name: str) -> dict[int, Decimal]:
    """The floor level of each location whose custom field `field_name` holds a number, by id."""
    if not field_name:
        return {}
    levels = {}
    for location in locations:
        value = (location.custom_field_data or {}).get(field_name)
        # A decimal custom field stores a float; a text one, or a bool, is no level.
        if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
            continue
        try:
            level = Decimal(str(value))
        except InvalidOperation:
            continue
        if level.is_finite():
            levels[location.pk] = level
    return levels


def _chain(location: 'Location', locations: Mapping[int, 'Location']) -> list['Location'] | None:
    """The location and its ancestors, the root first, or None when an ancestor is not in `locations`."""
    chain = [location]
    while chain[0].parent_id is not None:
        parent = locations.get(chain[0].parent_id)
        if parent is None:
            return None
        chain.insert(0, parent)
    return chain


def file_cards(
    cards: Iterable[RoomCard],
    locations: Mapping[int, 'Location'],
    levels: Mapping[int, Decimal],
    within: int | None = None,
) -> SiteIndex:
    """
    File each floor's card under the site, a building or a storey; `locations` are the reader's, by id.

    `levels` are the floor levels of those locations, by id, and a floor is filed under the
    nearest location above it, its own included, that has one. `within` is the location whose
    tab is drawn: it and the locations above it are in the page's title and way up, so they get
    no heading.
    """
    cards = list(cards)
    if not levels:
        return SiteIndex(plans=cards)
    location_within = locations.get(within) if within is not None else None
    above = {loc.pk for loc in _chain(location_within, locations) or []} if location_within else set()
    index = SiteIndex()
    buildings: dict[int | None, Building] = {}
    storeys: dict[int, Storey] = {}

    def building_of(location: 'Location | None') -> Building:
        key = location.pk if location is not None else None
        if key not in buildings:
            buildings[key] = Building(location=location)
        return buildings[key]

    for card in cards:
        if card.floor.location_id is None:
            index.plans.append(card)
            continue
        location = locations.get(card.floor.location_id)
        chain = _chain(location, locations) if location is not None else None
        if chain is None:
            index.loose.append(card)
            continue
        root = chain[0]
        storey_at = next((loc for loc in reversed(chain) if loc.pk in levels), None)
        if storey_at is None:
            building_of(root).plans.append(card)
            continue
        # A root with a level is a storey itself, so the storeys under it have no building either.
        building = building_of(None if root.pk in levels else root)
        if storey_at.pk not in storeys:
            storeys[storey_at.pk] = Storey(location=storey_at, level=levels[storey_at.pk])
            building.storeys.append(storeys[storey_at.pk])
        storeys[storey_at.pk].cards.append(card)

    for building in buildings.values():
        building.storeys.sort(key=lambda storey: (-storey.level, natural_key(storey.location.name)))
        building.headed = building.location is not None and building.location.pk not in above
        building.groups = _groups(building, above, location_within)
    index.buildings = sorted(
        buildings.values(),
        # The storeys of no building last: first, they would sit under the site plans as if they were some.
        key=lambda b: (b.location is None, natural_key(b.location.name if b.location else '')),
    )
    return index


def _groups(building: Building, above: set[int], location_within: 'Location | None') -> list[Group]:
    """
    The building's cards in runs: its own plans, then each storey's under its heading.

    A storey the page is about is named in the title, so on its tab and on its rooms' tabs its
    cards have no heading and are read in the location of the tab.
    """
    groups = [Group(storey=None, scope=building.location, cards=list(building.plans))] if building.plans else []
    for storey in building.storeys:
        if storey.location.pk in above:
            groups.append(Group(storey=None, scope=location_within, cards=list(storey.cards)))
        else:
            groups.append(Group(storey=storey, scope=storey.location, cards=list(storey.cards)))
    return groups
