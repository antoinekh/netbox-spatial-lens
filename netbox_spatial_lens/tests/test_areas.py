"""
A location drawn on a floor as an area: the outline it is given and where it is named.
"""

from types import SimpleNamespace

from django.test import SimpleTestCase

from netbox_spatial_lens.geometry import PlacedArea, outline_centre, outline_errors, point_in_outline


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


class AreaNameTest(SimpleTestCase):
    """Where the plan writes an area's name."""

    def test_a_rectangle_is_named_in_its_middle(self):
        self.assertEqual(placed([[0, 0], [100, 0], [100, 50], [0, 50]]).centre, (50.0, 25.0))

    def test_a_concave_area_is_named_inside_itself(self):
        # The centre of each of these lies outside it: in the bend of the L, or in the yard of the U.
        for name, points in (
            ('L', [[0, 0], [100, 0], [100, 20], [20, 20], [20, 100], [0, 100]]),
            ('thin L', [[0, 0], [100, 0], [100, 10], [10, 10], [10, 100], [0, 100]]),
            ('U', [[0, 0], [20, 0], [20, 80], [80, 80], [80, 0], [100, 0], [100, 100], [0, 100]]),
        ):
            with self.subTest(shape=name):
                self.assertFalse(point_in_outline(outline_centre(points), points))
                self.assertTrue(point_in_outline(placed(points).centre, points))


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
        self.assertEqual(set(entry), {'name', 'points', 'facts', 'url'})
