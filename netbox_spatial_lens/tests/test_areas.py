"""
A location drawn on a floor as an area: the outline it is given and where its name goes.
"""

from types import SimpleNamespace

from django.test import SimpleTestCase

from netbox_spatial_lens.area_labels import place_area_labels, rect_meets_outline
from netbox_spatial_lens.geometry import (
    FloorViewport,
    PlacedArea,
    PlacedRack,
    inner_centre,
    outline_centre,
    outline_errors,
    point_in_outline,
)
from netbox_spatial_lens.tests.base import rectangle_outline


def placed(points, name='Room 101'):
    """An area as the page draws it, without a database."""
    location = SimpleNamespace(pk=7, name=name)
    return PlacedArea(
        placement=SimpleNamespace(pk=5, location=location, points=points),
        url='/plugins/spatial-lens/floors/9/',
        facts=[('Racks', '192')],
    )


class OutlineErrorsTest(SimpleTestCase):
    def test_a_rectangle_inside_the_floor_is_accepted(self):
        self.assertEqual(outline_errors([[0, 0], [100, 0], [100, 50], [0, 50]], 100, 50), [])

    def test_fewer_than_three_corners_is_not_an_outline(self):
        self.assertTrue(outline_errors([[0, 0], [10, 10]], 100, 100))

    def test_a_corner_off_the_floor_is_refused(self):
        errors = outline_errors([[0, 0], [120, 0], [60, 50]], 100, 100)
        self.assertEqual(len(errors), 1)
        self.assertIn('120', errors[0])

    def test_a_corner_on_the_far_wall_is_accepted_whatever_the_float_makes_of_the_width(self):
        # 8.7 m is 869.9999999999999 cm as a float, and a page writes 37 ft, 1127.76 cm, as 1127.8.
        for width, wall in ((8.7 * 100, 870), (37 * 30.48, 1127.8)):
            with self.subTest(width=width):
                self.assertEqual(outline_errors([[0, 0], [wall, 0], [wall, 100], [0, 100]], width, 100), [])

    def test_a_corner_that_is_not_two_numbers_is_refused(self):
        for corner in ([1], [1, 'a'], [True, 1], 'ab', None, [1, 2, 3]):
            with self.subTest(corner=corner):
                self.assertTrue(outline_errors([[0, 0], [10, 0], corner], 100, 100))

    def test_an_outline_that_is_not_a_list_is_refused(self):
        self.assertTrue(outline_errors({'x': 1}, 100, 100))

    def test_too_many_corners_is_refused(self):
        many = [[i % 100, i % 50] for i in range(300)]
        self.assertTrue(outline_errors(many, 100, 100))

    def test_a_corner_on_an_edge_is_accepted(self):
        # The editor adds a corner on an edge with a double click, before it is dragged anywhere.
        self.assertEqual(outline_errors([[0, 0], [50, 0], [100, 0], [100, 50], [0, 50]], 100, 50), [])

    def test_an_l_shape_is_accepted(self):
        self.assertEqual(outline_errors([[0, 0], [60, 0], [60, 20], [30, 20], [30, 50], [0, 50]], 100, 50), [])

    def test_an_outline_whose_corners_lie_on_one_line_is_refused(self):
        errors = outline_errors([[0, 0], [50, 0], [100, 0]], 100, 50)
        self.assertEqual(len(errors), 1)
        self.assertIn('no area', errors[0])

    def test_a_repeated_corner_is_refused(self):
        for points in (
            [[0, 0], [100, 0], [100, 0], [0, 50]],
            [[0, 0], [100, 0], [100, 50], [0, 50], [0, 0]],
            [[0, 0], [50, 25], [100, 0], [100, 50], [50, 25], [0, 50]],
        ):
            with self.subTest(points=points):
                errors = outline_errors(points, 100, 50)
                self.assertEqual(len(errors), 1)
                self.assertIn('more than once', errors[0])

    def test_an_outline_that_crosses_itself_is_refused(self):
        bow_tie = [[0, 0], [100, 50], [100, 0], [0, 50]]
        errors = outline_errors(bow_tie, 100, 50)
        self.assertEqual(len(errors), 1)
        self.assertIn('crosses itself', errors[0])

    def test_an_edge_that_touches_another_is_refused(self):
        # The corner [50, 0] lands on the first edge, so the outline pinches into two.
        errors = outline_errors([[0, 0], [100, 0], [100, 50], [50, 0], [0, 50]], 100, 50)
        self.assertEqual(len(errors), 1)
        self.assertIn('crosses itself', errors[0])

    def test_a_spike_that_folds_back_on_its_edge_is_refused(self):
        errors = outline_errors([[0, 0], [100, 0], [50, 0], [50, 50], [0, 50]], 100, 50)
        self.assertEqual(len(errors), 1)
        self.assertIn('crosses itself', errors[0])

    def test_a_shape_is_judged_only_once_every_corner_is_on_the_floor(self):
        # One message for the corner off the floor, none about a shape drawn with it.
        errors = outline_errors([[0, 0], [120, 50], [100, 0], [0, 50]], 100, 50)
        self.assertEqual(len(errors), 1)
        self.assertIn('120', errors[0])


class OutlineCentreTest(SimpleTestCase):
    def test_the_centre_of_a_rectangle_is_its_middle(self):
        self.assertEqual(outline_centre([[0, 0], [100, 0], [100, 50], [0, 50]]), (50.0, 25.0))

    def test_the_centre_of_an_l_shape_is_weighted_by_area(self):
        # A bar along the top and an arm down the left, each 20 thick: the centre is pulled to their corner.
        x, y = outline_centre([[0, 0], [100, 0], [100, 20], [20, 20], [20, 100], [0, 100]])
        self.assertLess(x, 50)
        self.assertLess(y, 50)

    def test_a_flat_outline_falls_back_to_its_middle(self):
        self.assertEqual(outline_centre([[0, 0], [10, 0], [20, 0]]), (10.0, 0.0))


class InnerCentreTest(SimpleTestCase):
    """Where a leader starts inside its area: the centre, or the point inside nearest to it."""

    def test_the_inner_centre_of_a_rectangle_is_its_middle(self):
        self.assertEqual(inner_centre([[0, 0], [100, 0], [100, 50], [0, 50]]), (50.0, 25.0))

    def test_the_inner_centre_of_a_concave_area_lies_inside_it(self):
        # The centre of each of these lies outside it: in the bend of the L, or in the yard of the U.
        for name, points in (
            ('L', [[0, 0], [100, 0], [100, 20], [20, 20], [20, 100], [0, 100]]),
            ('thin L', [[0, 0], [100, 0], [100, 10], [10, 10], [10, 100], [0, 100]]),
            ('U', [[0, 0], [20, 0], [20, 80], [80, 80], [80, 0], [100, 0], [100, 100], [0, 100]]),
        ):
            with self.subTest(shape=name):
                self.assertFalse(point_in_outline(outline_centre(points), points))
                self.assertTrue(point_in_outline(inner_centre(points), points))


class AreaLabelTest(SimpleTestCase):
    """Where an area's name goes: inside it, on as many lines as it needs, or beside it on a leader."""

    # A plan seven metres square has ten centimetres to the em: a letter is about 5.5 cm wide, a line 12 cm tall.
    VIEW = FloorViewport(width=700, depth=700, step=100)
    SIZE = 10

    def place(self, *areas, taken=()):
        place_area_labels(areas, self.VIEW, taken)
        return [area.name_label for area in areas]

    @staticmethod
    def area(name, points):
        return SimpleNamespace(location=SimpleNamespace(name=name), points=points)

    @staticmethod
    def overlap(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    def assert_beside(self, label, area):
        """The name stands clear of its area, and the leader runs from inside the area to the name."""
        self.assertIsNotNone(label.leader)
        self.assertFalse(rect_meets_outline(label.box, area.points))
        (ax, ay), (bx, by) = label.leader
        self.assertTrue(point_in_outline((ax, ay), area.points))
        x0, y0, x1, y1 = label.box
        self.assertTrue(x0 <= bx <= x1 and y0 <= by <= y1)

    def test_a_name_that_fits_is_one_line_in_the_middle(self):
        (label,) = self.place(self.area('Hall', rectangle_outline(0, 0, 400, 200)))
        self.assertEqual(label.lines, ['Hall'])
        self.assertEqual((label.x, label.y), (200.0, 100.0))
        self.assertIsNone(label.leader)

    def test_a_name_too_wide_for_one_line_breaks_between_its_words(self):
        # About 88 cm on one line, in an area 70 cm wide.
        (label,) = self.place(self.area('Technical centre', rectangle_outline(0, 0, 70, 70)))
        self.assertEqual(label.lines, ['Technical', 'centre'])
        self.assertIsNone(label.leader)

    def test_a_name_finds_room_in_an_l_shape_whose_centre_is_outside_it(self):
        # Arms 60 cm wide: the centre of the area lies in the corner the L leaves out.
        l_shape = [[0, 0], [300, 0], [300, 60], [60, 60], [60, 300], [0, 300]]
        (label,) = self.place(self.area('Building B', l_shape))
        self.assertIsNone(label.leader)
        x0, y0, x1, y1 = label.box
        for corner in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            self.assertTrue(point_in_outline(corner, l_shape))

    def test_a_name_that_fits_nowhere_inside_stands_beside_its_area(self):
        small = self.area('Connecting wing', rectangle_outline(450, 450, 30, 30))
        (label,) = self.place(small)
        self.assert_beside(label, small)

    def test_a_leader_starts_just_inside_its_area_rather_than_crossing_it(self):
        tall = self.area('Connecting wing', rectangle_outline(450, 300, 50, 300))
        (label,) = self.place(tall)
        self.assert_beside(label, tall)
        (ax, ay), _ = label.leader
        self.assertLessEqual(min(ax - 450, 500 - ax, ay - 300, 600 - ay), self.SIZE + 1e-6)

    def test_names_beside_a_row_of_small_areas_cover_neither_each_other_nor_the_areas(self):
        row = [self.area(f'Annex {n}', rectangle_outline(400 + 30 * i, 450, 30, 30)) for i, n in enumerate('ABC')]
        labels = self.place(*row)
        for label, area in zip(labels, row, strict=True):
            self.assert_beside(label, area)
            for other in row:
                self.assertFalse(rect_meets_outline(label.box, other.points))
        for i, a in enumerate(labels):
            for b in labels[i + 1 :]:
                self.assertFalse(self.overlap(a.box, b.box))

    def test_a_name_inside_its_area_keeps_off_an_area_drawn_over_it(self):
        car_park = self.area('Car park', rectangle_outline(0, 0, 400, 60))
        west = self.area('West', rectangle_outline(0, 30, 200, 90))
        east = self.area('East', rectangle_outline(200, 30, 200, 90))
        label, _, _ = self.place(car_park, west, east)
        self.assertIsNone(label.leader)
        self.assertFalse(rect_meets_outline(label.box, west.points))
        self.assertFalse(rect_meets_outline(label.box, east.points))

    def test_a_name_beside_its_area_stays_on_the_floor(self):
        edge = self.area('Connecting wing', rectangle_outline(670, 300, 30, 30))
        (label,) = self.place(edge)
        x0, y0, x1, y1 = label.box
        self.assertTrue(0 <= x0 and x1 <= 700 and 0 <= y0 and y1 <= 700)

    def test_a_name_keeps_off_a_rack_in_its_area(self):
        # The rack stands where the name would go, in the middle of the hall.
        hall = self.area('Hall', rectangle_outline(0, 0, 400, 200))
        rack = (170, 50, 230, 150)
        (label,) = self.place(hall, taken=[rack])
        self.assertIsNone(label.leader)
        self.assertFalse(self.overlap(label.box, rack))

    def test_a_turned_rack_takes_its_turned_footprint(self):
        rack = PlacedRack(rack=None, x=100, y=100, rotation=90, width=60, depth=100, estimated=False, value=None)
        self.assertEqual(tuple(round(v, 6) for v in rack.box), (50, 70, 150, 130))


class SceneAreaTest(SimpleTestCase):
    """An area on the 3D floor: the same outline and way in as on the plan, in millimetres."""

    def test_the_outline_is_in_millimetres(self):
        from netbox_spatial_lens.floor_scene import SceneArea

        entry = SceneArea(placed([[0, 0], [100, 0], [100, 50], [0, 50]])).as_json()
        self.assertEqual(entry['points'], [[0.0, 0.0], [1000.0, 0.0], [1000.0, 500.0], [0.0, 500.0]])
        self.assertEqual(entry['url'], '/plugins/spatial-lens/floors/9/')
        self.assertIn(['Racks', '192'], entry['facts'])

    def test_it_sends_only_what_the_3d_floor_reads(self):
        from netbox_spatial_lens.floor_scene import SceneArea

        entry = SceneArea(placed([[0, 0], [100, 0], [100, 50]])).as_json()
        self.assertEqual(
            set(entry),
            {'name', 'points', 'colour', 'outline', 'dashed', 'value', 'band', 'facts', 'url'},
        )
