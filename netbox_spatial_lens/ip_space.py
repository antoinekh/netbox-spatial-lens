"""
An address space drawn as a heat map along a Hilbert curve.

The curve keeps neighbouring addresses next to each other on the page, and every aligned block
of addresses lands on a square, or on a rectangle of two squares when its size is an odd power
of two. So a prefix keeps its real place and its real size, and a free block shows as a hole of
the size it is.

A map draws one VRF, since two routing tables may use the same addresses and their prefixes
would cover the same place.

Usage follows NetBox's own rule, worked out for every prefix from one query for each kind of
object instead of a few per prefix: a container counts the addresses its child prefixes cover,
any other prefix counts its distinct IP addresses and the utilised ranges wholly inside it. Each
routing table keeps its prefixes, addresses and ranges sorted, so a prefix finds what it holds
by bisecting instead of reading them all.
"""

import heapq
import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import reduce
from ipaddress import ip_address
from operator import itemgetter, or_

import netaddr
from django.contrib.humanize.templatetags.humanize import intcomma
from django.db.models import CharField, Func, Q, QuerySet
from django.utils.safestring import SafeString, mark_safe
from django.utils.text import slugify
from ipam.choices import PrefixStatusChoices
from ipam.models import VRF, Prefix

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
# A block whose shorter side is under this many units is left to the colour of what holds it.
SMALLEST = 2.0
# An overview card draws a map about 256 pixels high, where this is two pixels.
THUMBNAIL_SMALLEST = 8.0
# How many free blocks and how many full prefixes the side panel lists.
LISTED = 6
# The usage the page rounds to 1%: a prefix below it reads as 0%, which ranks nothing, as an IPv6 /64 always does.
FULLEST_FROM = 0.5
# The largest count written out in digits: every IPv4 count, and IPv6 counts up to a /96.
LARGEST_IN_DIGITS = 2**32
SUPERSCRIPT = str.maketrans('0123456789', '⁰¹²³⁴⁵⁶⁷⁸⁹')
# The key of the global table, which is no VRF, wherever a VRF is named by its id.
GLOBAL = 'global'
CONTAINER = PrefixStatusChoices.STATUS_CONTAINER
# The band of a prefix whose usage the reader may not have counted, as its key and its label.
UNKNOWN = ('unknown', 'Usage unknown')
# The keys that stand beside role slugs and status names in one legend; neither can hold a colon.
FREE_BAND = 'lens:free'
CONTAINER_BAND = 'lens:container'
NO_ROLE_KEY = 'lens:no-role'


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

    @property
    def attributes(self) -> SafeString:
        """The rectangle as SVG attributes, written in one go because a map holds thousands of them."""
        return mark_safe(f'x="{self.x:.2f}" y="{self.y:.2f}" width="{self.width:.2f}" height="{self.height:.2f}"')


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    network: netaddr.IPNetwork
    rect: Rect
    depth: int = 0
    # None for a free block, and for a prefix whose addresses the reader may not view.
    percent: float | None = None
    status: str = ''
    role: str = ''
    scope: str = ''
    description: str = ''
    url: str = ''
    # Only the blocks one level down answer the pointer; deeper ones show through them.
    top: bool = False
    # Inside a prefix that holds addresses, so it is drawn as an outline over that prefix's gauge.
    nested: bool = False
    # Holds other prefixes, so it still answers the pointer when a filter leaves it out: a match can lie inside.
    holds: bool = False
    colour: str = ''
    status_colour: str = ''
    utilized: bool = False
    band: str = ''
    role_key: str = ''
    status_key: str = ''

    @property
    def level(self) -> Rect | None:
        """The part of a prefix filled to its usage, from the bottom up, as a gauge fills."""
        if self.kind is not BlockKind.PREFIX or self.nested or not self.percent:
            return None
        height = self.rect.height * self.percent / 100
        return Rect(self.rect.x, self.rect.y + self.rect.height - height, self.rect.width, height)

    @property
    def size(self) -> int:
        return self.network.size

    @property
    def label_chars(self) -> int:
        """The length of the block's longer label, its address; the other is at most four characters."""
        return len(str(self.network))

    @property
    def facts(self) -> list[tuple[str, str]]:
        rows = [('Addresses', address_count(self.size))]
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

    @property
    def vrf_id(self) -> int | None:
        return None if self.key == GLOBAL else int(self.key)


GLOBAL_TABLE = VrfChoice(GLOBAL, 'Global')


@dataclass(frozen=True, slots=True)
class Entry:
    """A prefix with its first and last address, which netaddr would work out again on every read."""

    prefix: Prefix
    first: int
    last: int

    @classmethod
    def of(cls, prefix: Prefix) -> 'Entry':
        return cls(prefix, prefix.prefix.first, prefix.prefix.last)

    @property
    def bounds(self) -> tuple[int, int]:
        return self.first, self.last

    @property
    def holds_addresses(self) -> bool:
        return self.prefix.status != CONTAINER

    @property
    def counts_addresses(self) -> bool:
        """Whether its usage comes from its IP addresses, rather than from its child prefixes or its mark."""
        return self.holds_addresses and not self.prefix.mark_utilized


@dataclass(frozen=True)
class Table:
    """One routing table in one IP version, each list in address order so a prefix finds what it holds by bisecting."""

    entries: list[Entry]
    starts: list[int]
    # The distinct host numbers of the table's IP addresses.
    hosts: list[int]
    # The utilised ranges as their first and last host numbers.
    ranges: list[tuple[int, int]]
    range_starts: list[int]

    @classmethod
    def of(cls, prefixes: list[Prefix], hosts: Iterable[int], ranges: list[tuple[int, int]]) -> 'Table':
        # A larger prefix comes before a smaller one that starts at the same address, as a parent before its child.
        entries = sorted(map(Entry.of, prefixes), key=lambda e: (e.first, -e.last))
        ranges = sorted(ranges)
        return cls(entries, [e.first for e in entries], sorted(hosts), ranges, [r[0] for r in ranges])

    def within(self, first: int, last: int) -> list[Entry]:
        """The prefixes between `first` and `last`, a prefix of exactly those bounds included, in address order."""
        low = bisect_left(self.starts, first)
        high = bisect_right(self.starts, last)
        return [e for e in self.entries[low:high] if e.last <= last]

    def count_hosts(self, first: int, last: int) -> int:
        return bisect_right(self.hosts, last) - bisect_left(self.hosts, first)

    def ranges_within(self, first: int, last: int) -> list[tuple[int, int]]:
        """The utilised ranges wholly between `first` and `last`, merged where they overlap."""
        merged: list[tuple[int, int]] = []
        for start, end in self.ranges[bisect_left(self.range_starts, first) : bisect_right(self.range_starts, last)]:
            if end > last:
                continue
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged


EMPTY_TABLE = Table.of([], [], [])

# A routing table in one IP version: the version, and the VRF's id or None for the global table.
TableKey = tuple[int, int | None]


@dataclass(frozen=True)
class Holdings:
    """The prefixes, IP addresses and utilised ranges of the spaces drawn, read once for all of them."""

    tables: dict[TableKey, Table]
    # The name of each VRF that holds a prefix, by its id.
    vrf_labels: dict[int, str]
    # Whether the reader may view the addresses and ranges a usage is counted from.
    counted: bool = True

    def table(self, version: int, vrf_id: int | None) -> Table:
        return self.tables.get((version, vrf_id), EMPTY_TABLE)

    def vrf_choices(self, root: netaddr.IPNetwork) -> list[VrfChoice]:
        """The VRFs with prefixes in `root`, the one to open on first."""
        return vrf_choices(
            (
                (vrf_id, entry.first, entry.last, entry.holds_addresses)
                for (version, vrf_id), table in self.tables.items()
                if version == root.version
                for entry in table.within(root.first, root.last)
            ),
            self.vrf_labels,
        )


@dataclass
class IPSpaceMap:
    root: netaddr.IPNetwork
    width: float
    height: float
    allocated: int
    # Whether the reader may view the addresses and ranges a usage is counted from.
    counted: bool = True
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
    def ratio(self) -> float:
        return self.width / self.height

    @property
    def colour(self) -> str:
        return utilisation_colour(self.allocated_percent)

    @property
    def painted(self) -> list[Block]:
        """Every block in paint order: the free space, the prefixes, then the containers' outlines over them."""
        return [
            *self.free,
            *(b for b in self.blocks if b.kind is BlockKind.PREFIX),
            *(b for b in self.blocks if b.kind is BlockKind.CONTAINER),
        ]

    @property
    def shades(self) -> list[Rect]:
        """
        The top containers, painted first in the container grey: what is too small to draw inside
        one keeps that grey instead of looking free.
        """
        return [b.rect for b in self.blocks if b.kind is BlockKind.CONTAINER and b.top]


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


class HostNumber(Func):
    """
    An IP address's host as text: its number for IPv4, which Python reads far faster than an
    address, or the address for IPv6, whose number does not fit PostgreSQL's bigint.
    """

    template = (
        "CASE WHEN family(%(expressions)s) = 4 THEN (%(expressions)s - '0.0.0.0'::inet)::text "
        'ELSE host(%(expressions)s) END'
    )
    output_field = CharField()


def address_count(count: int) -> str:
    """A number of addresses as an engineer reads it: in digits, or as a power of two past an IPv4 space."""
    if count <= LARGEST_IN_DIGITS:
        return intcomma(count)
    bits = round(math.log2(count))
    return ('' if count == 1 << bits else '≈ ') + f'2{str(bits).translate(SUPERSCRIPT)}'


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


def _index_bits(root: netaddr.IPNetwork, network: netaddr.IPNetwork) -> int:
    """How many bits, below the map's squares, number the blocks of `network`'s size."""
    return host_bits(root) - host_bits(root) % 2 - host_bits(network)


def place(root: netaddr.IPNetwork, network: netaddr.IPNetwork) -> Rect:
    """Where a network inside `root` lies on the map of `root`, in page units."""
    halves = host_bits(root) % 2
    square_bits = host_bits(root) - halves
    offset = network.first - root.first
    index_bits = _index_bits(root, network)
    if index_bits < 0:
        return Rect(0, 0, 1 + halves, 1).scaled(SIDE)
    index = (offset & ((1 << square_bits) - 1)) >> host_bits(network)
    return _in_square(index_bits, index).scaled(SIDE, shift_x=offset >> square_bits)


def shortest_side(root: netaddr.IPNetwork, network: netaddr.IPNetwork) -> float:
    """The shorter side of `network`'s block on the map of `root`, which its size alone decides."""
    return SIDE / (1 << max(0, (_index_bits(root, network) + 1) // 2))


def _denominator(prefix: Prefix) -> int:
    network = prefix.prefix
    if network.version == 4 and network.prefixlen < 31 and not prefix.is_pool:
        return network.size - 2
    return network.size


def _spans(bounds: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """The runs of addresses that `bounds`, first and last addresses in address order, cover together."""
    spans: list[tuple[int, int]] = []
    for first, last in bounds:
        if spans and first <= spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], max(spans[-1][1], last))
        else:
            spans.append((first, last))
    return spans


def _span_size(spans: Iterable[tuple[int, int]]) -> int:
    return sum(last - first + 1 for first, last in spans)


def usage(entry: Entry, table: Table) -> float:
    """A prefix's usage in percent, as NetBox's `Prefix.get_utilization()` gives it."""
    prefix = entry.prefix
    if prefix.mark_utilized:
        return 100.0
    if prefix.status == CONTAINER:
        children = (e.bounds for e in table.within(entry.first, entry.last) if e.bounds != entry.bounds)
        return min(100.0, _span_size(_spans(children)) * 100 / (entry.last - entry.first + 1))
    denominator = _denominator(prefix)
    held = table.ranges_within(entry.first, entry.last)
    in_ranges = _span_size(held)
    if in_ranges >= denominator:
        return 100.0
    hosts = table.count_hosts(entry.first, entry.last) - sum(table.count_hosts(*span) for span in held)
    return min(100.0, (in_ranges + hosts) * 100 / denominator)


def space_roots(aggregates: list[netaddr.IPNetwork], holdings: Holdings) -> list[netaddr.IPNetwork]:
    """
    Where a reader can start: every aggregate, then every prefix that lies in no aggregate and in
    no other prefix, whatever its VRF. Worked out from the prefixes the reader may view, since
    NetBox's stored depth also counts the parents they may not. Two networks nest or stay apart, so
    one pass in address order finds them all.
    """
    # An aggregate comes before a prefix of the same bounds, and a larger network before one it holds.
    networks = [(network.version, network.first, -network.last, 0, network) for network in aggregates]
    networks += [
        (version, entry.first, -entry.last, 1, entry.prefix.prefix)
        for (version, _), table in holdings.tables.items()
        for entry in table.entries
    ]
    networks.sort(key=itemgetter(0, 1, 2, 3))
    tops = []
    within_version, covered_to = 0, -1
    for version, _, negative_last, is_prefix, network in networks:
        if version == within_version and -negative_last <= covered_to:
            continue
        within_version, covered_to = version, -negative_last
        if is_prefix:
            tops.append(network)
    return [*aggregates, *tops]


def path_to(
    root: netaddr.IPNetwork, vrf: VrfChoice, aggregates: QuerySet, prefixes: QuerySet
) -> list[netaddr.IPNetwork]:
    """
    The way down to `root`: the space it lies in, then each prefix of `vrf` around it, `root` itself
    last where it is one. Empty when the reader may view nothing that holds it.
    """
    holding = {'prefix__net_contains_or_equals': str(root)}
    spaces = aggregates.filter(**holding).order_by('prefix').values_list('prefix', flat=True)
    held = list(prefixes.filter(**holding).order_by('prefix').values_list('prefix', 'vrf_id'))
    around = [*spaces, *(network for network, _ in held)]
    if not around:
        return []
    # The networks that hold one address nest, so in address order the widest comes first.
    start = around[0]
    inner = (network for network, vrf_id in held if vrf_id == vrf.vrf_id and network != start and network in start)
    # A prefix entered twice is one step.
    return [start, *dict.fromkeys(inner)]


def read_holdings(
    roots: list[netaddr.IPNetwork] | None,
    *,
    prefixes: QuerySet,
    addresses: QuerySet | None,
    ranges: QuerySet | None,
    vrf: VrfChoice | None = None,
) -> Holdings:
    """
    Everything the maps of `roots` draw, in one query for each kind of object however many
    spaces there are: of every space when `roots` is None, and of the one routing table `vrf`
    when it is named. `addresses` or `ranges` is None for a reader who may view none, whose
    holdings then say they count no usage.
    """
    if roots == []:
        return Holdings({}, {})
    in_vrf = Q() if vrf is None else Q(vrf__isnull=True) if vrf.vrf_id is None else Q(vrf_id=vrf.vrf_id)
    in_prefixes = in_hosts = in_ranges = Q()
    if roots is not None:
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
        # A range that starts outside a space cannot lie wholly inside one of its prefixes.
        in_ranges = reduce(or_, (Q(start_address__net_host_contained=str(root)) for root in roots))

    found: dict[TableKey, list[Prefix]] = defaultdict(list)
    vrf_labels: dict[int, str] = {}
    for prefix in (
        prefixes.filter(in_prefixes, in_vrf).select_related('vrf', 'role').prefetch_related('scope').order_by()
    ):
        found[(prefix.prefix.version, prefix.vrf_id)].append(prefix)
        if prefix.vrf_id:
            vrf_labels[prefix.vrf_id] = str(prefix.vrf)

    # A set, as NetBox counts an address entered twice once; PostgreSQL's DISTINCT is slower than Python's.
    hosts: dict[TableKey, set[int]] = defaultdict(set)
    held: dict[TableKey, list[tuple[int, int]]] = defaultdict(list)
    counted = addresses is not None and ranges is not None
    if counted:
        for text, vrf_id in (
            addresses.filter(in_hosts, in_vrf)
            .order_by()
            .annotate(host_number=HostNumber('address'))
            .values_list('host_number', 'vrf_id')
        ):
            if ':' in text:
                hosts[(6, vrf_id)].add(int(ip_address(text)))
            else:
                hosts[(4, vrf_id)].add(int(text))
        for start, end, vrf_id in (
            ranges.filter(in_ranges, in_vrf, mark_utilized=True)
            .order_by()
            .values_list('start_address', 'end_address', 'vrf_id')
        ):
            held[(start.version, vrf_id)].append((int(start.ip), int(end.ip)))

    keys = found.keys() | hosts.keys() | held.keys()
    return Holdings({key: Table.of(found[key], hosts[key], held[key]) for key in keys}, vrf_labels, counted)


# A prefix for the choice of a VRF: the VRF's id, the first and last address, and whether it holds addresses.
ChoiceRow = tuple[int | None, int, int, bool]


def vrf_choices(rows: Iterable[ChoiceRow], labels: dict[int, str]) -> list[VrfChoice]:
    """
    The VRFs of the prefixes in a space, the one to open on first: the most prefixes, then the
    most addresses in prefixes that hold them, then the global table.
    """
    counts: Counter = Counter()
    holding: dict[int | None, list[tuple[int, int]]] = defaultdict(list)
    for vrf_id, first, last, holds_addresses in rows:
        counts[vrf_id] += 1
        if holds_addresses:
            holding[vrf_id].append((first, last))
    choices = [
        VrfChoice(
            str(vrf_id) if vrf_id else GLOBAL,
            labels[vrf_id] if vrf_id else GLOBAL_TABLE.label,
            count,
            _span_size(_spans(sorted(holding[vrf_id]))),
        )
        for vrf_id, count in counts.items()
    ]
    return sorted(choices, key=lambda c: (-c.count, -c.covered, c.key != GLOBAL, c.label.lower()))


def read_vrf_choices(root: netaddr.IPNetwork, prefixes: QuerySet) -> list[VrfChoice]:
    """The VRFs with prefixes in `root`, from a query that reads only what the choice needs."""
    found = (
        prefixes.filter(prefix__net_contained_or_equal=str(root)).order_by().values_list('vrf_id', 'prefix', 'status')
    )
    rows = [(vrf_id, network.first, network.last, status != CONTAINER) for vrf_id, network, status in found]
    labels = {vrf.pk: str(vrf) for vrf in VRF.objects.filter(pk__in={row[0] for row in rows if row[0]})}
    return vrf_choices(rows, labels)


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


@dataclass(slots=True)
class Nesting:
    """How a prefix lies in the others on its map."""

    # How many prefixes of the map lie around it.
    depth: int = 0
    # Whether one of them holds addresses.
    under: bool = False
    # Whether a prefix of the map lies in it.
    holds: bool = False


def _nesting(entries: list[Entry]) -> dict[int, Nesting]:
    """
    How each prefix lies in the others, by pk; `entries` comes in address order. Counted from the
    prefixes on the map rather than read from NetBox's stored depth, which also counts the parents
    the reader may not view.
    """
    found: dict[int, Nesting] = {}
    # The prefixes around the current one, the closest last.
    around: list[tuple[Entry, Nesting]] = []
    for entry in entries:
        while around and around[-1][0].last < entry.first:
            around.pop()
        lies = Nesting()
        if around:
            holder, above = around[-1]
            # A prefix entered twice lies beside itself, not inside.
            deeper = holder.bounds != entry.bounds
            above.holds |= deeper
            lies = Nesting(above.depth + deeper, above.under or holder.holds_addresses)
        found[entry.prefix.pk] = lies
        around.append((entry, lies))
    return found


def free_space(
    root: netaddr.IPNetwork, allocated: list[tuple[int, int]], containers: list[tuple[int, int]]
) -> Iterator[netaddr.IPNetwork]:
    """
    The addresses of `root` outside the `allocated` runs as aligned blocks, cut at the edges of
    the `containers`, so a free block lies wholly inside or wholly outside each container.
    """
    edges = sorted({first for first, _ in containers} | {last + 1 for _, last in containers})
    start = root.first
    for first, last in [*allocated, (root.last + 1, root.last + 1)]:
        if first > start:
            cuts = edges[bisect_right(edges, start) : bisect_left(edges, first)]
            for cut in [*cuts, first]:
                yield from netaddr.iprange_to_cidrs(
                    netaddr.IPAddress(start, root.version), netaddr.IPAddress(cut - 1, root.version)
                )
                start = cut
        start = max(start, last + 1)


def build_ip_space(
    root: netaddr.IPNetwork,
    holdings: Holdings,
    vrf: VrfChoice = GLOBAL_TABLE,
    *,
    add_url: str = '',
    zoom: Callable[[netaddr.IPNetwork], str] = str,
    colour_by: ColourBy = ColourBy.USAGE,
    smallest: float = SMALLEST,
) -> IPSpaceMap:
    """The map of `root` in one VRF: its prefixes down to the smallest a reader can see, and its free blocks."""
    table = holdings.table(root.version, vrf.vrf_id)
    found = table.within(root.first, root.last)
    whole = (root.first, root.last)
    holder = next((e.prefix for e in found if e.bounds == whole), None)
    # A container at the root is the map's own frame; any other prefix there fills the map.
    inside = [e for e in found if e.bounds != whole or (e.prefix is holder and e.holds_addresses)]
    percents = {e.prefix.pk: usage(e, table) if holdings.counted or not e.counts_addresses else None for e in inside}
    nesting = _nesting(inside)
    # The few statuses on a map, each translated and coloured once rather than once per prefix.
    statuses: dict[str, tuple[str, str]] = {}

    def prefix_block(prefix: Prefix, listed: bool = False) -> Block:
        container = prefix.status == CONTAINER
        lies = nesting[prefix.pk]
        top = lies.depth == 0
        percent = percents[prefix.pk]
        if prefix.status not in statuses:
            statuses[prefix.status] = (
                prefix.get_status_display(),
                STATUS_COLOURS.get(prefix.get_status_color(), NO_DATA),
            )
        status, status_colour = statuses[prefix.status]
        return Block(
            kind=BlockKind.CONTAINER if container else BlockKind.PREFIX,
            network=prefix.prefix,
            rect=place(root, prefix.prefix),
            depth=lies.depth,
            top=top,
            nested=lies.under,
            holds=lies.holds,
            percent=percent,
            colour=NO_DATA if percent is None else utilisation_colour(percent),
            status_colour=status_colour,
            utilized=prefix.mark_utilized,
            role_key=prefix.role.slug if prefix.role else NO_ROLE_KEY,
            status_key=prefix.status,
            status=status,
            role=str(prefix.role or ''),
            scope=str(prefix.scope or ''),
            description=prefix.description,
            # Only a top block or a listed one is a link, and most blocks are neither.
            url='' if not (top or listed) else zoom(prefix.prefix) if container else prefix.get_absolute_url(),
        )

    top_containers = [e.bounds for e in inside if not e.holds_addresses and nesting[e.prefix.pk].depth == 0]
    top_starts = [first for first, _ in top_containers]

    def free_block(cidr: netaddr.IPNetwork) -> Block:
        holding = bisect_right(top_starts, cidr.first) - 1
        return Block(
            kind=BlockKind.FREE,
            network=cidr,
            rect=place(root, cidr),
            status='Free',
            top=holding < 0 or cidr.last > top_containers[holding][1],
            url=_add_link(add_url, cidr, vrf),
        )

    blocks = [prefix_block(e.prefix) for e in inside if shortest_side(root, e.prefix.prefix) >= smallest]
    # Only a prefix that holds addresses fills the map: the empty part of a container is free.
    allocated = _spans(e.bounds for e in inside if e.holds_addresses)
    free_networks = list(free_space(root, allocated, [e.bounds for e in inside if not e.holds_addresses]))
    free = [free_block(cidr) for cidr in free_networks if shortest_side(root, cidr) >= smallest]
    fullest = heapq.nsmallest(
        LISTED,
        (e for e in inside if e.holds_addresses and (percents[e.prefix.pk] or 0) >= FULLEST_FROM),
        key=lambda e: (-percents[e.prefix.pk], e.first, -e.last),
    )

    role_colours = _role_colours(blocks)
    painted, legend = recolour(blocks + free, colour_by, role_colours)
    return IPSpaceMap(
        root=root,
        width=SIDE * (1 + host_bits(root) % 2),
        height=SIDE,
        allocated=_span_size(allocated),
        counted=holdings.counted,
        vrf=vrf,
        description=holder.description if holder else '',
        # By depth, and in address order within a depth since the blocks were made in address order.
        blocks=sorted((b for b in painted if b.kind is not BlockKind.FREE), key=lambda b: b.depth),
        legend=legend,
        finders=finders(blocks, role_colours),
        free=[b for b in painted if b.kind is BlockKind.FREE],
        largest_free=[
            free_block(cidr) for cidr in heapq.nsmallest(LISTED, free_networks, key=lambda c: (-c.size, c.first))
        ],
        fullest=[prefix_block(e.prefix, listed=True) for e in fullest],
    )


def _role_colours(blocks: list[Block]) -> dict[str, str]:
    """One colour per role on the map, for the legend and the Role finder alike."""
    colours = distinct_colours(b.role_key for b in blocks if b.kind is not BlockKind.FREE)
    # The grey of a rack with no role, so a prefix with none reads the same.
    colours[NO_ROLE_KEY] = NO_ROLE
    return colours


def _name(block: Block, colour_by: ColourBy) -> tuple[str, str]:
    """The band a prefix falls in for `colour_by`, as its key and its label."""
    if colour_by is ColourBy.STATUS:
        return block.status_key, block.status
    if colour_by is ColourBy.ROLE:
        return block.role_key, block.role or 'No role'
    if colour_by is ColourBy.UTILIZED:
        return ('utilized', 'Marked utilized') if block.utilized else ('counted', 'Counted from its addresses')
    if block.percent is None:
        return UNKNOWN
    label = next(label for limit, _, label in UTILISATION if limit is None or block.percent < limit)
    return slugify(label), label


def recolour(
    blocks: list[Block], colour_by: ColourBy, role_colours: dict[str, str]
) -> tuple[list[Block], list[LegendEntry]]:
    """The blocks coloured and banded by what `colour_by` names, and the legend that goes with them."""
    prefixes = [b for b in blocks if b.kind is BlockKind.PREFIX]
    names = {_name(b, colour_by) for b in prefixes}
    if colour_by is ColourBy.USAGE:
        colours = {slugify(label): colour for _, colour, label in UTILISATION} | {UNKNOWN[0]: NO_DATA}
        names |= {(slugify(label), label) for _, _, label in UTILISATION}
    elif colour_by is ColourBy.STATUS:
        colours = {b.status_key: b.status_colour for b in prefixes}
    elif colour_by is ColourBy.UTILIZED:
        colours = {'utilized': STATUS_COLOURS['purple'], 'counted': STATUS_COLOURS['blue']}
    else:
        colours = role_colours

    recoloured = []
    for block in blocks:
        if block.kind is BlockKind.PREFIX:
            key, _ = _name(block, colour_by)
            block = replace(block, colour=colours[key], band=key)
        else:
            block = replace(block, band=FREE_BAND if block.kind is BlockKind.FREE else CONTAINER_BAND)
        recoloured.append(block)

    counts = Counter(b.band for b in recoloured)
    order = [*(slugify(label) for _, _, label in UTILISATION), UNKNOWN[0]] if colour_by is ColourBy.USAGE else None
    rows = sorted(names, key=lambda n: order.index(n[0]) if order else n[1].lower())
    legend = [LegendEntry(colours[key], label, counts[key], key) for key, label in rows]
    legend += [
        # The theme's own colours, which the map paints a free block and a container's shade with.
        LegendEntry('var(--lens-bg)', 'Free', counts[FREE_BAND], FREE_BAND),
        LegendEntry('var(--lens-subtle-bg-strong)', 'Container', counts[CONTAINER_BAND], CONTAINER_BAND),
    ]
    return recoloured, legend


def finders(blocks: list[Block], role_colours: dict[str, str]) -> list[tuple[str, str, list[FieldValue]]]:
    """The role and status of the prefixes on the map, to tick: group, label and rows."""
    prefixes = [b for b in blocks if b.kind is not BlockKind.FREE]
    roles = {b.role_key: b.role or 'No role' for b in prefixes}
    statuses = {b.status_key: b.status for b in prefixes}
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
