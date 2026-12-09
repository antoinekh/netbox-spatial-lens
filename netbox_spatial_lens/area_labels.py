"""
Where each area's name is drawn on a floor: inside the area where it fits, else beside it on a leader.

Python decides every place, so the floor page and the site page's thumbnails draw a name where they
are told, and the rules are tested without a browser.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import combinations

from netbox_spatial_lens.geometry import (
    EM_PER_CHAR,
    LABEL_GRID,
    FloorViewport,
    PlacedArea,
    Rect,
    inner_centre,
    outline_bounds,
    outline_centre,
    outline_edges,
    point_in_outline,
)

__all__ = ('AreaLabel', 'place_area_labels', 'rect_meets_outline')

Point = tuple[float, float]

# One line of a name and the space to the next, in em.
LINE_HEIGHT = 1.2
# The halo and some air on every side of a name, in em, so two names never touch and a wide word still fits.
LABEL_PAD = 0.3
# A name broken into more lines than this reads as a list rather than as a name.
MAX_LABEL_LINES = 4
# How far from its area a name may stand, in em: near first, so the leader stays short.
LABEL_GAPS = (0.5, 1.5, 3, 5, 8, 12)
# Where a name may stand beside its area: above, below, right, left, then the corners.
LABEL_SIDES = ((0, -1), (0, 1), (1, 0), (-1, 0), (1, -1), (-1, -1), (1, 1), (-1, 1))


def _touch(a: Rect, b: Rect) -> bool:
    """Whether two rectangles share any ground, borders included."""
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _overlap(a: Rect, b: Rect) -> bool:
    """Whether two rectangles share more than a border."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _segment_meets_rect(a: Sequence[float], b: Sequence[float], rect: Rect) -> bool:
    """Whether the segment from a to b touches a rectangle, by clipping it as Liang and Barsky do."""
    (ax, ay), (bx, by) = a, b
    x0, y0, x1, y1 = rect
    dx, dy = bx - ax, by - ay
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0:
            if q < 0:
                return False
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
        if t0 > t1:
            return False
    return True


def rect_meets_outline(rect: Rect, points: Sequence[Sequence[float]]) -> bool:
    """Whether a rectangle (x0, y0, x1, y1) and an outline share any ground, borders included."""
    x0, y0, x1, y1 = rect
    return point_in_outline(((x0 + x1) / 2, (y0 + y1) / 2), points) or any(
        _segment_meets_rect(a, b, rect) for a, b in outline_edges(points)
    )


def _rect_inside_outline(rect: Rect, points: Sequence[Sequence[float]]) -> bool:
    """Whether a rectangle lies wholly inside an outline: its middle inside, and no edge reaching into it."""
    x0, y0, x1, y1 = rect
    # Shrunk by a hair, so a name whose air touches a wall still counts as inside.
    inner = (x0 + 1e-6, y0 + 1e-6, x1 - 1e-6, y1 - 1e-6)
    return point_in_outline(((x0 + x1) / 2, (y0 + y1) / 2), points) and not any(
        _segment_meets_rect(a, b, inner) for a, b in outline_edges(points)
    )


def _wraps(name: str) -> list[list[str]]:
    """The ways to break a name between its words: on one line, then on each count of lines as evenly as it goes."""
    words = name.split()
    if len(words) < 2:
        return [[name]]
    wraps = []
    for count in range(1, min(len(words), MAX_LABEL_LINES) + 1):
        splits = (
            [' '.join(words[i:j]) for i, j in zip((0, *breaks), (*breaks, len(words)), strict=True)]
            for breaks in combinations(range(1, len(words)), count - 1)
        )
        wraps.append(min(splits, key=lambda lines: max(map(len, lines))))
    return wraps


def _label_extent(lines: Sequence[str], size: float) -> tuple[float, float]:
    """The width and height a name covers, with its halo and air."""
    return (
        (max(map(len, lines)) * EM_PER_CHAR + 2 * LABEL_PAD) * size,
        (len(lines) * LINE_HEIGHT + 2 * LABEL_PAD) * size,
    )


@dataclass
class AreaLabel:
    """Where an area's name is drawn: its lines centred on x, y, and the leader to the area when it stands outside."""

    lines: list[str]
    x: float
    y: float
    size: float
    # From a point inside the area to the nearest point of the name; None when the name is inside.
    leader: tuple[Point, Point] | None = None

    @property
    def box(self) -> Rect:
        """The ground the name covers, as x0, y0, x1, y1."""
        width, height = _label_extent(self.lines, self.size)
        return (self.x - width / 2, self.y - height / 2, self.x + width / 2, self.y + height / 2)

    @property
    def rows(self) -> list[tuple[str, float]]:
        """Each line and the y of its middle."""
        top = self.y - (len(self.lines) - 1) * LINE_HEIGHT * self.size / 2
        return [(line, top + i * LINE_HEIGHT * self.size) for i, line in enumerate(self.lines)]

    @property
    def dot(self) -> float:
        """The radius of the dot that marks where the leader starts in the area."""
        return self.size * 0.2


def _nearest_first(centre: Point, span: Rect, steps: int = LABEL_GRID) -> Iterator[Point]:
    """Points of a grid over `span`, the one nearest `centre` first; the grid is only worked out if that one fails."""
    cx, cy = centre
    x0, y0, x1, y1 = span
    yield (min(max(cx, x0), x1), min(max(cy, y0), y1))
    grid = [
        (x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * j / steps) for i in range(steps + 1) for j in range(steps + 1)
    ]
    yield from sorted(grid, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)


def _leader_start(points: Sequence[Sequence[float]], centre: Point, end: Point, size: float) -> Point:
    """
    Where a leader from `end` meets the area on its way to `centre`, moved one em inside it.

    So the line reaches into the area it names, which tells two areas side by side apart, and
    does not cross a large one to its middle.
    """
    (sx, sy), (ex, ey) = centre, end
    dx, dy = ex - sx, ey - sy
    first = 1.0
    for (x0, y0), (x1, y1) in outline_edges(points):
        fx, fy = x1 - x0, y1 - y0
        cross = dx * fy - dy * fx
        if cross == 0:
            continue
        t = ((x0 - sx) * fy - (y0 - sy) * fx) / cross
        u = ((x0 - sx) * dy - (y0 - sy) * dx) / cross
        if 0 <= t <= first and 0 <= u <= 1:
            first = t
    reach = first * (dx * dx + dy * dy) ** 0.5
    if reach == 0:
        return centre
    # Halfway in at most, so the dot of a small area stays inside it.
    keep = first * (1 - min(size, reach / 2) / reach)
    return (sx + dx * keep, sy + dy * keep)


def _label_inside(
    area: PlacedArea, size: float, others: list[tuple[PlacedArea, Rect]], placed: list[Rect]
) -> AreaLabel | None:
    """The name on as few lines as fit inside its area, nearest its centre, clear of other areas and names."""
    bounds = outline_bounds(area.points)
    # Only what overlaps the area can be in the way of a name inside it.
    near = [other for other, other_bounds in others if other is not area and _touch(other_bounds, bounds)]
    taken = [box for box in placed if _touch(box, bounds)]
    centre = outline_centre(area.points)
    x0, y0, x1, y1 = bounds
    for lines in _wraps(area.location.name):
        width, height = _label_extent(lines, size)
        if width > x1 - x0 or height > y1 - y0:
            continue
        span = (x0 + width / 2, y0 + height / 2, x1 - width / 2, y1 - height / 2)
        for x, y in _nearest_first(centre, span):
            box = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            # The rectangles first, since in a hall full of racks they turn most places down cheaply.
            if (
                not any(_overlap(box, other) for other in taken)
                and _rect_inside_outline(box, area.points)
                and not any(rect_meets_outline(box, other.points) for other in near)
            ):
                return AreaLabel(lines, x, y, size)
    return None


def _label_beside(
    area: PlacedArea, size: float, width: float, depth: float, others: list[tuple[PlacedArea, Rect]], placed: list[Rect]
) -> AreaLabel:
    """
    The name outside its area, on a leader from inside it.

    It stays on the floor and off the other names where it can, then covers as few other areas
    as it can, then stands on one line, then as near as it can.
    """
    x0, y0, x1, y1 = outline_bounds(area.points)
    anchor = inner_centre(area.points)
    wraps = _wraps(area.location.name)[:2]
    # Only what lies within the farthest place a name may stand can be in its way.
    reach = max(LABEL_GAPS) * size + max(max(_label_extent(lines, size)) for lines in wraps)
    placed = [box for box in placed if _touch(box, (x0 - reach, y0 - reach, x1 + reach, y1 + reach))]
    best = None
    for rank, lines in enumerate(wraps):
        w, h = _label_extent(lines, size)
        for gap in LABEL_GAPS:
            for sx, sy in LABEL_SIDES:
                # Every place is clear of the area's bounds, so the name never covers its own area.
                x = (x0 + x1) / 2 if sx == 0 else x1 + gap * size + w / 2 if sx > 0 else x0 - gap * size - w / 2
                y = (y0 + y1) / 2 if sy == 0 else y1 + gap * size + h / 2 if sy > 0 else y0 - gap * size - h / 2
                label = AreaLabel(lines, x, y, size)
                box = label.box
                end = (min(max(anchor[0], box[0]), box[2]), min(max(anchor[1], box[1]), box[3]))
                score = (
                    not (box[0] >= 0 and box[1] >= 0 and box[2] <= width and box[3] <= depth),
                    sum(_overlap(box, other) for other in placed),
                    sum(
                        _touch(other_bounds, box) and rect_meets_outline(box, other.points)
                        for other, other_bounds in others
                        if other is not area
                    ),
                    rank,
                    (end[0] - anchor[0]) ** 2 + (end[1] - anchor[1]) ** 2,
                )
                if best is None or score < best[0]:
                    best = (score, label, end)
    _, label, end = best
    label.leader = (_leader_start(area.points, anchor, end, size), end)
    return label


def place_area_labels(areas: Sequence[PlacedArea], view: FloorViewport, taken: Sequence[Rect] = ()) -> None:
    """
    Give each area on a floor drawn in `view` a place for its name, as `name_label`.

    A name goes inside its area, broken between its words where one line is too wide, clear of
    every other area and name and of what is `taken`, such as the racks; the smallest areas
    choose first, since they have the fewest places. A name that fits nowhere inside stands
    beside its area on a leader instead, so no two names are drawn over each other.
    """
    size, width, depth = view.font, view.width, view.depth
    others = [(area, outline_bounds(area.points)) for area in areas]
    placed: list[Rect] = list(taken)
    beside: list[PlacedArea] = []
    smallest_first = sorted(others, key=lambda entry: (entry[1][2] - entry[1][0]) * (entry[1][3] - entry[1][1]))
    for area, _ in smallest_first:
        area.name_label = _label_inside(area, size, others, placed)
        if area.name_label is None:
            beside.append(area)
        else:
            placed.append(area.name_label.box)
    for area in beside:
        area.name_label = _label_beside(area, size, width, depth, others, placed)
        placed.append(area.name_label.box)
