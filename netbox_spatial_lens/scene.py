"""
The inside of a rack, as a 3D scene.

The rack `elevation` describes in rack units, in millimetres: where each device box sits in the
cabinet, which images go on its faces, and the path every cable takes through the cable
managers. The browser only draws what this decides, so the routing tests without a browser.

Built from a `RackElevation` rather than from the database. The elevation has already applied
the reader's permissions, resolved the cables in bulk, placed the devices in rack units and
coloured them, and a second walk of the same rows would be a second answer that could disagree
with the first.

The axes follow the renderer: x to the right when facing the front of the rack, y up, and z
towards the reader standing at the front. The origin is the centre of the cabinet's footprint
on the floor.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from netbox.plugins import get_plugin_config

from netbox_spatial_lens.elevation import RackElevation, unit_offset
from netbox_spatial_lens.geometry import MM_PER_INCH, natural_key, rack_footprint_cm

__all__ = (
    'Box',
    'CabinetFrame',
    'RackScene',
    'SceneBand',
    'SceneCable',
    'SceneDevice',
    'build_scene',
    'cabinet_height',
    'device_box',
    'scene_device',
)

# One rack unit, by the EIA-310 standard.
UNIT_MM = 44.45
# The cabinet below the lowest unit and above the highest one.
PLINTH_MM = 100.0
ROOF_MM = 60.0
# How far each mounting rail sits inside the cabinet, front and rear. The space behind the rear
# rail is where the cables are laced, and the space in front of the front rail is where the
# ones that leave a faceplate are.
RAIL_SETBACK_MM = 100.0
# The gap between two stacked devices, so a stack of 1U boxes reads as boxes and not as a wall.
DEVICE_GAP_MM = 1.0
# How far in from each end of the faceplate a cable can leave, clear of the rack ears.
EAR_MM = 22.0
# A cable manager needs room for at least a few lanes, whatever the cabinet claims its width is.
MIN_MANAGER_MM = 40.0
# The side panel, which the managers must not run through.
PANEL_MM = 12.0
# Between one lane and the next, in both directions. Close enough to read as one bundle, far
# enough apart that a tube of its own can be picked.
LANE_PITCH_MM = 9.0
# The lanes start this far behind the rear rail, and end this far short of the cabinet's back.
# In front of the front rail they are laid out the same way, towards the door.
LACING_NEAR_MM = 16.0
LACING_FAR_MM = 20.0
# How far a cable leaving the rack rises above the roof before it ends in its marker. Every
# marker ends at the same height, in its own lane; the browser stacks the names of the ones on
# show, since a switch's seventeen uplinks at seventeen heights are a staircase over the rack.
EXIT_RISE_MM = 140.0

# The cable manager each kind of cable runs in. Power on one side and data on the other is how
# a cabinet is dressed, so a power lead never shares a lane with an uplink.
LEFT, RIGHT = 'left', 'right'
MANAGER_OF_KIND = {'power': LEFT}

# The two sides of the cabinet a cable can leave a device from, and be laced on.
FRONT, REAR = 'front', 'rear'
# The face of its device a port is on, for the kinds of port that settle it themselves: a patch
# panel's ports are named for their faces, and power comes in at the back of anything. For every
# other kind the role of the device decides, by the `front_cabled_roles` setting.
FACE_OF_PORT = {'frontport': FRONT, 'rearport': REAR, 'powerport': REAR}


@dataclass
class Box:
    """
    An axis-aligned box: its centre and its size, in millimetres.
    """

    x: float
    y: float
    z: float
    w: float
    h: float
    d: float

    @property
    def rear_z(self) -> float:
        """The face of the box that looks towards the back of the rack."""
        return self.z - self.d / 2

    @property
    def front_z(self) -> float:
        """The face of the box that looks towards the front of the rack."""
        return self.z + self.d / 2

    def face_z(self, side: str) -> float:
        return self.front_z if side == FRONT else self.rear_z

    def as_json(self) -> list[float]:
        return [_mm(v) for v in (self.x, self.y, self.z, self.w, self.h, self.d)]


@dataclass
class SceneDevice:
    """
    One device in the cabinet, once, whichever faces it shows on.
    """

    device: object
    box: Box
    # The side of the cabinet the device's own front looks out of. A device mounted on the rear
    # shows its front image at the back of the rack.
    facing: str
    front_image: str
    rear_image: str
    colour: str
    band: str
    label: str
    facts: list[str]
    # Finder group -> the space-separated ids the device carries for it, the same ids the
    # finders' rows are picked by.
    filters: dict[str, str] = field(default_factory=dict)

    def as_json(self) -> dict:
        device = self.device
        return {
            'id': device.pk,
            'label': self.label,
            'url': device.get_absolute_url(),
            'assetTag': device.asset_tag or '',
            'box': self.box.as_json(),
            'facing': self.facing,
            'images': {'front': self.front_image, 'rear': self.rear_image},
            'colour': self.colour,
            'band': self.band,
            'facts': self.facts,
            'filters': self.filters,
        }


@dataclass
class SceneCable:
    """
    One cable, as the path it takes through the cabinet.
    """

    run: object
    manager: str
    points: list[tuple[float, float, float]]
    # Where a cable leaving the rack is named. None for a cable that stays in it.
    end_label: str | None = None

    def as_json(self) -> dict:
        run = self.run
        return {
            'id': run.cable.pk,
            'kind': run.kind,
            'colour': run.colour,
            'deviceId': run.local_device.pk,
            'peerDeviceId': run.peer_device.pk if run.internal and run.peer_device else None,
            'termination': f'{run.termination_type}/{run.termination_id}',
            'internal': self.end_label is None,
            'label': f'{run.local_name} → {run.peer_name}',
            'endLabel': self.end_label,
            'points': [[_mm(v) for v in point] for point in self.points],
        }


@dataclass
class SceneBand:
    """
    A run of units that holds no device: reserved or free.
    """

    box: Box
    label: str
    reservation: object = None

    def as_json(self) -> dict:
        return {
            'id': self.reservation.pk if self.reservation else None,
            'label': self.label,
            'box': self.box.as_json(),
        }


@dataclass
class RackScene:
    """
    Everything the 3D drawing of one rack needs.
    """

    rack: object
    frame: 'CabinetFrame'
    units: list[tuple[int, float]]
    devices: list[SceneDevice] = field(default_factory=list)
    cables: list[SceneCable] = field(default_factory=list)
    reservations: list[SceneBand] = field(default_factory=list)
    free: list[SceneBand] = field(default_factory=list)

    @property
    def depth(self) -> float:
        return self.frame.depth

    @property
    def height(self) -> float:
        return self.frame.height

    @property
    def front_rail_z(self) -> float:
        return self.frame.front_rail_z

    @property
    def rear_rail_z(self) -> float:
        return self.frame.rear_rail_z

    @property
    def managers(self) -> dict[str, tuple[float, float]]:
        return self.frame.managers

    def as_json(self) -> dict:
        return {
            'rack': {
                'name': self.rack.name,
                **self.frame.as_json(),
                'unitHeight': UNIT_MM,
                'managers': {side: [_mm(x), _mm(w)] for side, (x, w) in self.managers.items()},
                'units': [[unit, _mm(y)] for unit, y in self.units],
            },
            'devices': [d.as_json() for d in self.devices],
            'cables': [c.as_json() for c in self.cables],
            'reservations': [r.as_json() for r in self.reservations],
            'free': [f.as_json() for f in self.free],
        }


def cabinet_height(units: float) -> float:
    """
    How tall a cabinet of `units` rack units stands, plinth and roof included, in millimetres.

    Shared with the floor, so a rack is as tall in the room as it is when you look inside it.
    """
    return PLINTH_MM + units * UNIT_MM + ROOF_MM


def _mm(value: float) -> float:
    # A tenth of a millimetre is finer than anything drawn, and keeps the page's JSON short.
    return round(value, 1)


class CabinetFrame:
    """
    A cabinet's measurements, and the conversion from rack units into them.

    Public so every drawing of a rack builds the same cabinet: the rack's own view, and the
    floor when it shows the devices in each rack.
    """

    def __init__(self, rack) -> None:
        width_cm, depth_cm, _ = rack_footprint_cm(rack)
        # The rails decide the faceplate: a 19-inch rack takes 482.6 mm devices.
        self.faceplate = float(rack.width or 19) * MM_PER_INCH
        # A cabinet recorded narrower than its own faceplate plus two managers is a data error,
        # and drawing it as recorded would put the cables through the devices.
        self.width = max(width_cm * 10, self.faceplate + 2 * (MIN_MANAGER_MM + PANEL_MM))
        self.depth = max(depth_cm * 10, 2 * RAIL_SETBACK_MM + UNIT_MM)
        self.interior = rack.u_height * UNIT_MM
        self.height = cabinet_height(rack.u_height)

        self.front_rail_z = self.depth / 2 - RAIL_SETBACK_MM
        available = self.depth - 2 * RAIL_SETBACK_MM
        mounting = float(rack.mounting_depth) if rack.mounting_depth else available
        self.mounting_depth = min(mounting, available)
        self.rear_rail_z = self.front_rail_z - self.mounting_depth

        inner = self.faceplate / 2
        outer = self.width / 2 - PANEL_MM
        manager_width = outer - inner
        centre = inner + manager_width / 2
        self.managers = {LEFT: (-centre, manager_width), RIGHT: (centre, manager_width)}

    def y_bottom(self, offset: float) -> float:
        """
        The bottom of something the elevation placed, in millimetres above the floor.

        The elevation gives rack units above the bottom of the cabinet, with `desc_units` and
        `starting_unit` already applied, so this is a change of unit and nothing more.
        """
        return PLINTH_MM + offset * UNIT_MM

    def lane(self, manager: str, index: int, side: str = REAR) -> tuple[float, float]:
        """
        The x and z of one lane in a manager, behind the rear rail or in front of the front one.

        Lanes fill the manager's cross-section column by column. A manager with more cables
        than lanes starts again from the first, which overlaps two tubes rather than routing a
        cable outside the cabinet.
        """
        columns, rows = self._grid(manager)
        index %= columns * rows
        if side == FRONT:
            # Outer columns first, and each filled to its depth before the next is begun. The
            # unit numbers are beside the front rail, and a cable laced close to the devices
            # would run down the middle of them.
            column, row = columns - 1 - index // rows, index % rows
        else:
            # Inner columns first on both sides, so a short run hugs the devices.
            column, row = index % columns, index // columns
        return self._column_x(manager, column), self._row_z(side, row)

    def crossing(self, manager: str, turn: int, side: str) -> tuple[float, float]:
        """
        Where a cable passes the devices on its way to the other side of the cabinet: the x of
        its line through the manager, and the z it leaves the manager at on `side`, the side it
        arrives on.

        `turn` counts the cables that go round the side at one height. They take the manager's
        columns in turn and arrive at their own depths, so two cables to one device are two
        lines. More of them than the manager has columns share a line, as lanes do when a
        manager is full.
        """
        columns, rows = self._grid(manager)
        return self._column_x(manager, turn % columns), self._row_z(side, turn % rows)

    def _grid(self, manager: str) -> tuple[int, int]:
        """How many lanes a manager holds side by side, and how many behind one another."""
        _, width = self.managers[manager]
        columns = max(1, int(width // LANE_PITCH_MM))
        rows = max(1, int((RAIL_SETBACK_MM - LACING_NEAR_MM - LACING_FAR_MM) // LANE_PITCH_MM))
        return columns, rows

    def _column_x(self, manager: str, column: int) -> float:
        """The x of a column of a manager, counted outwards from the devices."""
        centre, width = self.managers[manager]
        columns, _ = self._grid(manager)
        offset = (column + 0.5) * width / columns - width / 2
        return centre - offset if manager == LEFT else centre + offset

    def _row_z(self, side: str, row: int) -> float:
        """The z of a row of lanes, counted away from the rail on `side`."""
        if side == FRONT:
            return self.front_rail_z + LACING_NEAR_MM + row * LANE_PITCH_MM
        return self.rear_rail_z - LACING_NEAR_MM - row * LANE_PITCH_MM

    def as_json(self) -> dict:
        """What a drawing needs to build the cabinet around the devices."""
        return {
            'width': _mm(self.width),
            'depth': _mm(self.depth),
            'height': _mm(self.height),
            'plinth': PLINTH_MM,
            'interior': _mm(self.interior),
            'faceplate': _mm(self.faceplate),
            'frontRailZ': _mm(self.front_rail_z),
            'rearRailZ': _mm(self.rear_rail_z),
        }


def device_box(frame: CabinetFrame, mounted) -> Box:
    """
    Where a mounted device sits in its cabinet, in the cabinet's own millimetres: centred on its
    footprint, with the front of the cabinet towards +z.
    """
    device = mounted.device
    depth = frame.mounting_depth if device.device_type.is_full_depth else frame.mounting_depth / 2
    if mounted.face == 'rear':
        z = frame.rear_rail_z + depth / 2
    else:
        z = frame.front_rail_z - depth / 2
    height = mounted.units * UNIT_MM
    return Box(
        x=0.0,
        y=frame.y_bottom(mounted.offset) + height / 2,
        z=z,
        w=frame.faceplate,
        h=height - DEVICE_GAP_MM,
        d=depth,
    )


def _image_url(image) -> str:
    return image.url if image else ''


def _facts(mounted, ports: bool) -> list[str]:
    """
    The lines of a device's hover card, below its name. The port count only where the ports
    were loaded, which the rack's own view does and a whole floor of devices does not.
    """
    device = mounted.device
    # A float, because NetBox stores the position as a Decimal and `:g` keeps its `.0`.
    facts = [str(device.device_type), f'U{float(device.position):g} · mounted {mounted.face}']
    if device.asset_tag:
        facts.insert(0, f'Asset tag {device.asset_tag}')
    # What the colouring says about the device, first: a band's colour alone cannot say "3 of 48
    # cabled" or the day its support ends, and the floor's hover card names its reading too.
    if mounted.value is not None and mounted.value.has_data:
        facts[:0] = [mounted.value.label, *(f'{label}: {text}' for label, text in mounted.value.facts)]
    if ports:
        facts.append(f'{mounted.connected_count} of {mounted.port_count} ports connected')
    return facts


def scene_device(frame: CabinetFrame, mounted, ports: bool = True, tags: Sequence[str] | None = None) -> SceneDevice:
    """
    One mounted device, ready to draw. `ports` says whether its ports were loaded, so its hover
    card can count them. `tags` is its tag slugs where the caller read them in bulk; without
    them they are read from the device, which the caller then prefetches.
    """
    device = mounted.device
    if tags is None:
        tags = [tag.slug for tag in device.tags.all()]
    filters = {'device-tags': ' '.join(tags)}
    filters.update({cell.filter.group: cell.keys for cell in mounted.field_cells})
    return SceneDevice(
        device=device,
        box=device_box(frame, mounted),
        facing=mounted.face,
        front_image=_image_url(device.device_type.front_image),
        rear_image=_image_url(device.device_type.rear_image),
        colour=mounted.colour,
        band=mounted.band,
        label=mounted.label,
        facts=_facts(mounted, ports),
        filters=filters,
    )


def _port_side(termination_type: str, mounted, front_roles: Sequence[str]) -> str:
    """
    The side of the cabinet a cable leaves a device from: the one its port looks out of.

    NetBox does not record which face of a device a port is on. Three kinds of port settle it
    themselves (`FACE_OF_PORT`). For the rest the role of the device decides: one whose slug
    holds a word of the `front_cabled_roles` setting has its ports on its front, which is where
    a switch has them, and every other device on its back, which is where a server does.

    A device mounted on the rear has its own front at the back of the rack, so its faces are
    the other way round.
    """
    face = FACE_OF_PORT.get(termination_type.rsplit('.', 1)[-1])
    if face is None:
        slug = mounted.device.role.slug
        face = FRONT if any(word and word in slug for word in front_roles) else REAR
    if mounted.face == REAR:
        return REAR if face == FRONT else FRONT
    return face


def _sides(runs, mounted_by_id: dict, front_roles: Sequence[str]) -> dict[tuple[int, int], str]:
    """
    The side of the cabinet each cable leaves each device from, keyed by (cable id, device id).

    An empty `front_cabled_roles` turns the rule off, for every kind of port and whichever way
    round a device is mounted: each cable then leaves from the back of the rack, which is the
    drawing as it was before the setting.
    """

    def side(termination_type: str, device_id: int) -> str:
        if not front_roles:
            return REAR
        return _port_side(termination_type, mounted_by_id[device_id], front_roles)

    sides = {}
    for run in runs:
        sides[(run.cable.pk, run.local_device.pk)] = side(run.termination_type, run.local_device.pk)
        if _is_internal(run, mounted_by_id):
            sides[(run.cable.pk, run.peer_device.pk)] = side(run.peer_termination_type, run.peer_device.pk)
    return sides


def _exit_points(
    runs, boxes: dict[int, Box], sides: dict[tuple[int, int], str]
) -> dict[tuple[int, int], tuple[float, float, float]]:
    """
    Where each cable leaves each device it is plugged into, keyed by (cable id, device id).

    NetBox does not record where a port sits on a faceplate, so the ends on one face of a device
    are spread evenly across it, in port order. Power ports go to the left, where the power
    manager is, so the leads do not cross the data cables on their way out.
    """
    ends: dict[tuple[int, str], list[tuple[bool, list, int]]] = {}
    for run in runs:
        is_data = MANAGER_OF_KIND.get(run.kind, RIGHT) == RIGHT
        attached = [(run.local_device.pk, run.local_name)]
        if _is_internal(run, boxes):
            attached.append((run.peer_device.pk, run.peer_port_name))
        for device_id, port_name in attached:
            side = sides[(run.cable.pk, device_id)]
            ends.setdefault((device_id, side), []).append((is_data, natural_key(port_name), run.cable.pk))

    points = {}
    for (device_id, side), face_ends in ends.items():
        box = boxes[device_id]
        usable = box.w - 2 * EAR_MM
        face_ends.sort()
        for index, (_, _, cable_id) in enumerate(face_ends):
            x = box.x - usable / 2 + (index + 0.5) * usable / len(face_ends)
            points[(cable_id, device_id)] = (x, box.y, box.face_z(side))
    return points


def _is_internal(run, placed) -> bool:
    """Whether the far end is on a device drawn in this cabinet too. `placed` is keyed by device id."""
    return run.internal and run.peer_device is not None and run.peer_device.pk in placed


def _end_label(run) -> str:
    """
    What a cable leaving the rack is named at its marker: where it goes, as briefly as that is
    true. The far rack when there is one, since that is where you would walk to.
    """
    if run.peer_rack:
        return f'{run.peer_rack} · {run.peer_name}'
    return run.peer_name


def _route(frame: CabinetFrame, runs, boxes: dict[int, Box], sides: dict[tuple[int, int], str]) -> list[SceneCable]:
    """
    The path of every cable. One runs up or down a lane on the side of the cabinet it leaves
    its device from. Where its far end is on the other side, it passes the devices there in
    the manager, at the height of the device it is going to, the way a lead is taken round the
    side of a cabinet rather than through it. The cables that do so at one height each take a
    line of their own (`CabinetFrame.crossing`).
    """
    exits = _exit_points(runs, boxes, sides)
    # Lanes are handed out in the order the cables leave the rack from the top down, so
    # neighbouring devices get neighbouring lanes and their vertical runs stay side by side.
    ordered = sorted(runs, key=lambda r: (-boxes[r.local_device.pk].y, natural_key(r.local_name)))
    next_lane = {(manager, side): 0 for manager in (LEFT, RIGHT) for side in (FRONT, REAR)}
    # How many cables have gone round the side so far, by manager and height.
    crossed: dict[tuple[str, float], int] = {}
    exit_y = frame.height + EXIT_RISE_MM

    cables = []
    for run in ordered:
        manager = MANAGER_OF_KIND.get(run.kind, RIGHT)
        side = sides[(run.cable.pk, run.local_device.pk)]
        index = next_lane[(manager, side)]
        next_lane[(manager, side)] += 1
        lane_x, lane_z = frame.lane(manager, index, side)

        start = exits[(run.cable.pk, run.local_device.pk)]
        points = [start, (start[0], start[1], lane_z), (lane_x, start[1], lane_z)]
        if _is_internal(run, boxes):
            end = exits[(run.cable.pk, run.peer_device.pk)]
            points.append((lane_x, end[1], lane_z))
            far_side = sides[(run.cable.pk, run.peer_device.pk)]
            if far_side != side:
                turn = crossed.get((manager, end[1]), 0)
                crossed[(manager, end[1])] = turn + 1
                cross_x, far_z = frame.crossing(manager, turn, far_side)
                if cross_x != lane_x:
                    points.append((cross_x, end[1], lane_z))
                points.append((cross_x, end[1], far_z))
                lane_z = far_z
            points += [(end[0], end[1], lane_z), end]
            cables.append(SceneCable(run=run, manager=manager, points=points))
        else:
            points.append((lane_x, exit_y, lane_z))
            cables.append(SceneCable(run=run, manager=manager, points=points, end_label=_end_label(run)))
    return cables


def _band_box(frame: CabinetFrame, band) -> Box:
    height = band.units * UNIT_MM
    return Box(
        x=0.0,
        y=frame.y_bottom(band.offset) + height / 2,
        z=(frame.front_rail_z + frame.rear_rail_z) / 2,
        w=frame.faceplate,
        h=height - DEVICE_GAP_MM,
        d=frame.mounting_depth,
    )


def build_scene(elevation: RackElevation) -> RackScene:
    """
    Lay a rack out in 3D, from the elevation of it the reader is allowed to see.
    """
    rack = elevation.rack
    frame = CabinetFrame(rack)

    devices = [scene_device(frame, mounted) for mounted in elevation.devices]
    boxes = {d.device.pk: d.box for d in devices}
    mounted_by_id = {mounted.device.pk: mounted for mounted in elevation.devices}
    # A run the elevation could not attach to a cable row has nothing to be picked by.
    runs = [run for run in elevation.runs if run.cable is not None and run.local_device.pk in boxes]
    front_roles = [str(word).lower() for word in get_plugin_config('netbox_spatial_lens', 'front_cabled_roles') or []]
    sides = _sides(runs, mounted_by_id, front_roles)

    return RackScene(
        rack=rack,
        frame=frame,
        units=[
            (unit, frame.y_bottom(unit_offset(rack, unit, 1)) + UNIT_MM / 2)
            for unit in range(rack.starting_unit, rack.starting_unit + rack.u_height)
        ],
        devices=devices,
        cables=_route(frame, runs, boxes, sides),
        reservations=[
            SceneBand(box=_band_box(frame, band), label=band.label, reservation=band.reservation)
            for band in elevation.reservations
        ],
        free=[SceneBand(box=_band_box(frame, band), label=band.label) for band in elevation.free if band.label],
    )
