"""
An address space drawn as a heat map along a Hilbert curve.

The curve keeps neighbouring addresses next to each other on the page, and every aligned block
of addresses lands on a square, or on a rectangle of two squares when its size is an odd power
of two. So a prefix keeps its real place and its real size, and a free block shows as a hole of
the size it is.

A map draws one VRF, since two routing tables may use the same addresses and their prefixes
would cover the same place.

Usage follows NetBox's own rule, worked out for every prefix in a few queries instead of a few
per prefix: a container counts the addresses its child prefixes cover, any other prefix counts
its IP addresses and the ranges marked as utilised.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import reduce
from operator import or_

import netaddr
from django.db.models import Q
from django.utils.text import slugify
from ipam.choices import PrefixStatusChoices

from netbox_spatial_lens.colouring import LegendEntry
from netbox_spatial_lens.field_filters import FieldValue
from netbox_spatial_lens.palette import (
    NO_DATA,
    NO_ROLE,
    STATUS_COLOURS,
    UTILISATION,
    distinct_colours,
    utilisation_colour,
)

# The side of a square map in the page's units; a map of an odd number of host bits is twice as wide.
SIDE = 1000
# A block narrower than this many units is left to the colour of what holds it.
SMALLEST = 2.0
# How many free blocks and how many full prefixes the side panel lists.
LISTED = 6
# The key of the global table, which is no VRF, wherever a VRF is named by its id.
GLOBAL = 'global'


class BlockKind(Enum):
    CONTAINER = 'container'
    PREFIX = 'prefix'
    FREE = 'free'


class ColourBy(Enum):
    """What the colour of a prefix says; its fill level always says how full it is."""

    USAGE = 'usage'
    STATUS = 'status'
    ROLE = 'role'
    UTILIZED = 'utilized'

    @property
    def label(self) -> str:
        return {
            ColourBy.USAGE: 'Usage',
            ColourBy.STATUS: 'Status',
            ColourBy.ROLE: 'Role',
            ColourBy.UTILIZED: 'Mark utilized',
        }[self]


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    def union(self, other: 'Rect') -> 'Rect':
        x, y = min(self.x, other.x), min(self.y, other.y)
        right = max(self.x + self.width, other.x + other.width)
        bottom = max(self.y + self.height, other.y + other.height)
        return Rect(x, y, right - x, bottom - y)

    def scaled(self, by: float, shift_x: float = 0) -> 'Rect':
        return Rect((self.x + shift_x) * by, self.y * by, self.width * by, self.height * by)


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    network: netaddr.IPNetwork
    rect: Rect
    depth: int = 0
    percent: float | None = None
    status: str = ''
    role: str = ''
    scope: str = ''
    description: str = ''
    url: str = ''
    # Only the blocks one level down answer the pointer; deeper ones show through them.
    top: bool = False
    colour: str = ''
    status_colour: str = ''
    utilized: bool = False
    band: str = ''
    role_key: str = ''
    status_key: str = ''

    @property
    def level(self) -> Rect | None:
        """The part of a prefix filled to its usage, from the bottom up, as a gauge fills."""
        if self.kind is not BlockKind.PREFIX or not self.percent:
            return None
        height = self.rect.height * self.percent / 100
        return Rect(self.rect.x, self.rect.y + self.rect.height - height, self.rect.width, height)

    @property
    def size(self) -> int:
        return self.network.size

    @property
    def facts(self) -> list[tuple[str, str]]:
        rows = [('Addresses', f'{self.size:,}')]
        rows += [
            (label, value)
            for label, value in (
                ('Status', self.status),
                ('Role', self.role),
                ('Scope', self.scope),
                ('Description', self.description),
                ('Marked utilized', 'Yes' if self.utilized else ''),
            )
            if value
        ]
        return rows

    @property
    def action(self) -> str:
        if self.kind is BlockKind.CONTAINER:
            return 'Click to look inside'
        if self.kind is BlockKind.FREE:
            return 'Click to add a prefix here' if self.url else ''
        return 'Click to open the prefix'


@dataclass(frozen=True)
class VrfChoice:
    """A VRF that holds prefixes in a space, and how much: the map draws one at a time."""

    key: str
    label: str
    count: int = 0
    covered: int = 0


GLOBAL_TABLE = VrfChoice(GLOBAL, 'Global')


@dataclass(frozen=True)
class Holdings:
    """The prefixes, IP addresses and utilised ranges of the spaces drawn, read once for all of them."""

    prefixes: list
    # Each IP address as its version, its number and its VRF id: the number alone of ::1 is in 0.0.0.0/8.
    hosts: list[tuple[int, int, int | None]]
    ranges: list


@dataclass
class IPSpaceMap:
    root: netaddr.IPNetwork
    width: float
    height: float
    allocated: int
    vrf: VrfChoice = GLOBAL_TABLE
    description: str = ''
    blocks: list[Block] = field(default_factory=list)
    free: list[Block] = field(default_factory=list)
    largest_free: list[Block] = field(default_factory=list)
    fullest: list[Block] = field(default_factory=list)
    legend: list = field(default_factory=list)
    finders: list = field(default_factory=list)

    @property
    def size(self) -> int:
        return self.root.size

    @property
    def allocated_percent(self) -> float:
        return self.allocated * 100 / self.size

    @property
    def free_percent(self) -> float:
        return 100 - self.allocated_percent

    @property
    def ratio(self) -> float:
        return self.width / self.height

    @property
    def colour(self) -> str:
        return utilisation_colour(self.allocated_percent)


@dataclass(frozen=True)
class SpaceCard:
    """A space on the overview: its map in the VRF it opens on, and where a click leads."""

    space: IPSpaceMap
    url: str

    @property
    def root(self) -> netaddr.IPNetwork:
        return self.space.root

    @property
    def vrf(self) -> VrfChoice:
        return self.space.vrf


def host_bits(network: netaddr.IPNetwork) -> int:
    return (32 if network.version == 4 else 128) - network.prefixlen


def hilbert_point(order: int, index: int) -> tuple[int, int]:
    """The cell that comes `index`-th along a Hilbert curve of 2^order by 2^order cells."""
    x = y = 0
    side = 1
    rest = index
    while side < (1 << order):
        rx = 1 & (rest // 2)
        ry = 1 & (rest ^ rx)
        if ry == 0:
            if rx == 1:
                x, y = side - 1 - x, side - 1 - y
            x, y = y, x
        x += side * rx
        y += side * ry
        rest //= 4
        side *= 2
    return x, y


def _in_square(bits: int, index: int) -> Rect:
    """Where the `index`-th of 2^bits equal blocks lies in a unit square."""
    if bits % 2:
        # Two blocks of the next finer level follow each other on the curve, so they touch.
        return _in_square(bits + 1, index * 2).union(_in_square(bits + 1, index * 2 + 1))
    order = bits // 2
    side = 1 / (1 << order)
    x, y = hilbert_point(order, index)
    return Rect(x * side, y * side, side, side)


def place(root: netaddr.IPNetwork, network: netaddr.IPNetwork) -> Rect:
    """Where a network inside `root` lies on the map of `root`, in page units."""
    halves = host_bits(root) % 2
    square_bits = host_bits(root) - halves
    offset = network.first - root.first
    index_bits = square_bits - host_bits(network)
    if index_bits < 0:
        return Rect(0, 0, 1 + halves, 1).scaled(SIDE)
    index = (offset & ((1 << square_bits) - 1)) >> host_bits(network)
    return _in_square(index_bits, index).scaled(SIDE, shift_x=offset >> square_bits)


def _denominator(prefix) -> int:
    network = prefix.prefix
    if network.version == 4 and network.prefixlen < 31 and not prefix.is_pool:
        return network.size - 2
    return network.size


def usage(prefixes: list, hosts: list[tuple[int, int | None]], ranges: list) -> dict[int, float]:
    """Each prefix's usage in percent, as NetBox's `Prefix.get_utilization()` gives it."""
    by_vrf: dict[int | None, list[int]] = {}
    for host, vrf_id in hosts:
        by_vrf.setdefault(vrf_id, []).append(host)
    for found in by_vrf.values():
        found.sort()

    result = {}
    for prefix in prefixes:
        network = prefix.prefix
        if prefix.mark_utilized:
            result[prefix.pk] = 100.0
        elif prefix.status == PrefixStatusChoices.STATUS_CONTAINER:
            children = netaddr.IPSet(
                other.prefix
                for other in prefixes
                if other.vrf_id == prefix.vrf_id and other.prefix in network and other.prefix != network
            )
            result[prefix.pk] = min(100.0, children.size * 100 / network.size)
        else:
            held = netaddr.IPSet(
                netaddr.IPRange(r.start_address.ip, r.end_address.ip)
                for r in ranges
                if r.mark_utilized and r.vrf_id == prefix.vrf_id
            ) & netaddr.IPSet([network])
            found = by_vrf.get(prefix.vrf_id, [])
            inside = found[bisect_left(found, network.first) : bisect_right(found, network.last)]
            if held:
                counted = sum(1 for host in inside if netaddr.IPAddress(host, network.version) not in held)
            else:
                counted = len(inside)
            result[prefix.pk] = min(100.0, (held.size + counted) * 100 / _denominator(prefix))
    return result


def within(network: netaddr.IPNetwork, root: netaddr.IPNetwork) -> bool:
    """Whether `network` lies in `root`; netaddr refuses to compare an IPv4 network with an IPv6 one."""
    return network.version == root.version and network in root


def space_roots(aggregates, prefixes) -> list[netaddr.IPNetwork]:
    """Where a reader can start: every aggregate, then every top-level prefix outside all of them."""
    roots = [aggregate.prefix for aggregate in aggregates.order_by('prefix')]
    covered = [*roots]
    for prefix in prefixes.filter(_depth=0).order_by('prefix'):
        # A top-level prefix in each of several VRFs is one space.
        if not any(within(prefix.prefix, network) for network in covered):
            roots.append(prefix.prefix)
            covered.append(prefix.prefix)
    return roots


def read_holdings(roots: Iterable[netaddr.IPNetwork], *, prefixes, addresses, ranges) -> Holdings:
    """Everything the maps of `roots` draw, in three queries however many spaces there are."""
    roots = list(roots)
    if not roots:
        return Holdings([], [], [])
    in_prefixes = reduce(or_, (Q(prefix__net_contained_or_equal=str(root)) for root in roots))
    in_hosts = reduce(
        or_,
        (
            Q(
                address__host_between=(
                    netaddr.IPAddress(root.first, version=root.version),
                    netaddr.IPAddress(root.last, version=root.version),
                )
            )
            for root in roots
        ),
    )
    in_ranges = reduce(or_, (Q(start_address__net_host_contained=str(root)) for root in roots))
    return Holdings(
        prefixes=list(
            prefixes.filter(in_prefixes)
            .select_related('vrf', 'role')
            .prefetch_related('scope')
            .order_by('_depth', 'prefix')
        ),
        hosts=[
            (address.version, int(address.ip), vrf_id)
            for address, vrf_id in addresses.filter(in_hosts).values_list('address', 'vrf_id')
        ],
        ranges=list(ranges.filter(in_ranges, mark_utilized=True)),
    )


def _vrf_key(prefix) -> str:
    return str(prefix.vrf_id) if prefix.vrf_id else GLOBAL


def vrf_choices(root: netaddr.IPNetwork, holdings: Holdings) -> list[VrfChoice]:
    """
    The VRFs with prefixes in `root`, the one to open on first: the most prefixes, then the most
    addresses in prefixes that hold them, then the global table.
    """
    counts: Counter = Counter()
    covered: dict[str, netaddr.IPSet] = {}
    labels = {}
    for prefix in holdings.prefixes:
        if not within(prefix.prefix, root):
            continue
        key = _vrf_key(prefix)
        counts[key] += 1
        labels[key] = str(prefix.vrf) if prefix.vrf_id else GLOBAL_TABLE.label
        held = covered.setdefault(key, netaddr.IPSet())
        if prefix.status != PrefixStatusChoices.STATUS_CONTAINER:
            held.add(prefix.prefix)
    choices = [VrfChoice(key, labels[key], counts[key], covered[key].size) for key in counts]
    return sorted(choices, key=lambda c: (-c.count, -c.covered, c.key != GLOBAL, c.label.lower()))


def choose_vrf(choices: list[VrfChoice], asked: str | None) -> VrfChoice:
    """The VRF asked for if the space holds it, else the one the space opens on."""
    found = next((choice for choice in choices if choice.key == asked), None)
    if found:
        return found
    if asked == GLOBAL:
        return GLOBAL_TABLE
    return choices[0] if choices else GLOBAL_TABLE


def _add_link(add_url: str, cidr: netaddr.IPNetwork, vrf: VrfChoice) -> str:
    """NetBox's form to add a prefix in a free block, in the VRF of the map."""
    if not add_url:
        return ''
    return f'{add_url}?prefix={cidr}' + (f'&vrf={vrf.key}' if vrf.key != GLOBAL else '')


def build_ip_space(
    root: netaddr.IPNetwork,
    holdings: Holdings,
    vrf: VrfChoice = GLOBAL_TABLE,
    *,
    add_url: str = '',
    zoom: Callable[[netaddr.IPNetwork], str] = str,
    colour_by: ColourBy = ColourBy.USAGE,
) -> IPSpaceMap:
    """The map of `root` in one VRF: its prefixes down to the smallest a reader can see, and its free blocks."""
    vrf_id = None if vrf.key == GLOBAL else int(vrf.key)
    inside = [p for p in holdings.prefixes if p.vrf_id == vrf_id and within(p.prefix, root)]
    holder = next((p for p in inside if p.prefix == root), None)
    inside = [p for p in inside if p.prefix != root]
    hosts = [
        (host, found)
        for version, host, found in holdings.hosts
        if found == vrf_id and version == root.version and root.first <= host <= root.last
    ]
    held_ranges = [
        r
        for r in holdings.ranges
        if r.vrf_id == vrf_id
        and r.start_address.version == root.version
        and root.first <= int(r.start_address.ip) <= root.last
    ]
    percents = usage(inside, hosts, held_ranges)

    top_depth = min((p._depth for p in inside), default=0)
    blocks = []
    for prefix in inside:
        rect = place(root, prefix.prefix)
        if rect.width < SMALLEST:
            continue
        container = prefix.status == PrefixStatusChoices.STATUS_CONTAINER
        blocks.append(
            Block(
                kind=BlockKind.CONTAINER if container else BlockKind.PREFIX,
                network=prefix.prefix,
                rect=rect,
                depth=prefix._depth,
                top=prefix._depth == top_depth,
                percent=percents[prefix.pk],
                colour=utilisation_colour(percents[prefix.pk]),
                status_colour=STATUS_COLOURS.get(prefix.get_status_color(), NO_DATA),
                utilized=prefix.mark_utilized,
                role_key=prefix.role.slug if prefix.role else 'none',
                status_key=prefix.status,
                status=prefix.get_status_display(),
                role=str(prefix.role or ''),
                scope=str(prefix.scope or ''),
                description=prefix.description,
                url=zoom(prefix.prefix) if container else prefix.get_absolute_url(),
            )
        )

    # Only a prefix that holds addresses fills the map: the empty part of a container is free.
    allocated = netaddr.IPSet(p.prefix for p in inside if p.status != PrefixStatusChoices.STATUS_CONTAINER)
    outer = [b.network for b in blocks if b.top and b.kind is BlockKind.CONTAINER]
    free = []
    for cidr in (netaddr.IPSet([root]) - allocated).iter_cidrs():
        rect = place(root, cidr)
        if rect.width >= SMALLEST:
            free.append(
                Block(
                    kind=BlockKind.FREE,
                    network=cidr,
                    rect=rect,
                    status='Free',
                    top=not any(cidr in network for network in outer),
                    url=_add_link(add_url, cidr, vrf),
                )
            )

    drawn, legend = recolour(blocks + free, colour_by)
    return IPSpaceMap(
        root=root,
        width=SIDE * (1 + host_bits(root) % 2),
        height=SIDE,
        allocated=allocated.size,
        vrf=vrf,
        description=holder.description if holder else '',
        blocks=sorted((b for b in drawn if b.kind is not BlockKind.FREE), key=lambda b: (b.depth, b.network)),
        legend=legend,
        finders=finders(blocks),
        free=[b for b in drawn if b.kind is BlockKind.FREE],
        largest_free=sorted(free, key=lambda b: (-b.size, b.network))[:LISTED],
        fullest=sorted(
            (b for b in blocks if b.kind is BlockKind.PREFIX and b.percent), key=lambda b: (-b.percent, b.network)
        )[:LISTED],
    )


def _name(block: Block, colour_by: ColourBy) -> tuple[str, str]:
    """The band a prefix falls in for `colour_by`, as its key and its label."""
    if colour_by is ColourBy.STATUS:
        return block.status_key, block.status
    if colour_by is ColourBy.ROLE:
        return block.role_key, block.role or 'No role'
    if colour_by is ColourBy.UTILIZED:
        return ('utilized', 'Marked utilized') if block.utilized else ('counted', 'Counted from its addresses')
    label = next(label for limit, _, label in UTILISATION if limit is None or block.percent < limit)
    return slugify(label), label


def recolour(blocks: list[Block], colour_by: ColourBy) -> tuple[list[Block], list[LegendEntry]]:
    """The blocks coloured and banded by what `colour_by` names, and the legend that goes with them."""
    prefixes = [b for b in blocks if b.kind is BlockKind.PREFIX]
    names = {_name(b, colour_by) for b in prefixes}
    if colour_by is ColourBy.USAGE:
        colours = {slugify(label): colour for _, colour, label in UTILISATION}
        names |= {(slugify(label), label) for _, _, label in UTILISATION}
    elif colour_by is ColourBy.STATUS:
        colours = {b.status_key: b.status_colour for b in prefixes}
    elif colour_by is ColourBy.UTILIZED:
        colours = {'utilized': STATUS_COLOURS['purple'], 'counted': STATUS_COLOURS['blue']}
    else:
        colours = distinct_colours(key for key, _ in names)
        colours['none'] = NO_ROLE

    recoloured = []
    for block in blocks:
        if block.kind is BlockKind.PREFIX:
            key, _ = _name(block, colour_by)
            block = replace(block, colour=colours[key], band=key)
        else:
            block = replace(block, band=block.kind.value)
        recoloured.append(block)

    counts = Counter(b.band for b in recoloured)
    order = [slugify(label) for _, _, label in UTILISATION] if colour_by is ColourBy.USAGE else None
    rows = sorted(names, key=lambda n: order.index(n[0]) if order else n[1].lower())
    legend = [LegendEntry(colours[key], label, counts[key], key) for key, label in rows]
    legend += [
        # The theme's own colours, which are the ones the map paints a free block and a container with.
        LegendEntry('var(--lens-bg)', 'Free', counts['free'], 'free'),
        LegendEntry('var(--lens-subtle-bg-strong)', 'Container', counts['container'], 'container'),
    ]
    return recoloured, legend


def finders(blocks: list[Block]) -> list[tuple[str, str, list[FieldValue]]]:
    """The role and status of the prefixes on the map, to tick: group, label and rows."""
    prefixes = [b for b in blocks if b.kind is not BlockKind.FREE]

    roles = {b.role_key: b.role or 'No role' for b in prefixes}
    statuses = {b.status_key: b.status for b in prefixes}
    role_colours = distinct_colours(roles)
    # The grey the legend gives a prefix with no role, so the two never disagree.
    role_colours['none'] = NO_ROLE
    return [
        ('iprole', 'Role', _rows(prefixes, 'role_key', roles, role_colours)),
        (
            'ipstatus',
            'Status',
            _rows(prefixes, 'status_key', statuses, {b.status_key: b.status_colour for b in prefixes}),
        ),
    ]


def _rows(prefixes: list[Block], key: str, labels: dict[str, str], colours: dict[str, str]) -> list[FieldValue]:
    """One finder row per value of `key` among the prefixes, with how many carry it."""
    counts = Counter(getattr(b, key) for b in prefixes)
    return [
        FieldValue(value, labels[value], colours.get(value, NO_DATA), counts[value])
        for value in sorted(counts, key=lambda v: labels[v].lower())
    ]
