"""
A location drawn on a floor as an area: the outline it is given and where its name goes.
"""

from django.test import SimpleTestCase

from netbox_spatial_lens.geometry import outline_centre, outline_errors, rectangle_outline


class OutlineErrorsTest(SimpleTestCase):
    def test_a_rectangle_inside_the_floor_is_accepted(self):
        self.assertEqual(outline_errors([[0, 0], [100, 0], [100, 50], [0, 50]], 100, 50), [])

    def test_fewer_than_three_corners_is_not_an_outline(self):
        self.assertTrue(outline_errors([[0, 0], [10, 10]], 100, 100))

    def test_a_corner_off_the_floor_is_refused(self):
        errors = outline_errors([[0, 0], [120, 0], [60, 50]], 100, 100)
        self.assertEqual(len(errors), 1)
        self.assertIn('120', errors[0])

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
        # A 20 x 20 square with a 20 x 80 arm: the centre is pulled into the arm.
        x, y = outline_centre([[0, 0], [100, 0], [100, 20], [20, 20], [20, 100], [0, 100]])
        self.assertLess(x, 50)
        self.assertLess(y, 50)

    def test_a_flat_outline_falls_back_to_its_middle(self):
        self.assertEqual(outline_centre([[0, 0], [10, 0], [20, 0]]), (10.0, 0.0))


class RectangleOutlineTest(SimpleTestCase):
    def test_a_rectangle_is_four_corners_clockwise_from_the_top_left(self):
        self.assertEqual(rectangle_outline(10, 20, 30, 40), [[10, 20], [40, 20], [40, 60], [10, 60]])
