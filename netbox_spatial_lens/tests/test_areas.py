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


class AreaEditorScriptTest(SimpleTestCase):
    """The editor's handling of an area, which the suite cannot run, read off the script."""

    def test_a_double_click_finds_the_area_under_the_pointer(self):
        from pathlib import Path

        import netbox_spatial_lens

        script = (Path(netbox_spatial_lens.__file__).parent / 'static' / 'netbox_spatial_lens' / 'areas.js').read_text()
        handler = script.split("addEventListener('dblclick'", 1)[1].split('\n  });', 1)[0]
        # The press captured the pointer, so Chrome sends the double click to the plan itself, and
        # its target is never the corner or the edge under the pointer.
        self.assertNotIn('event.target', handler)
        self.assertIn('elementFromPoint', handler)


class SceneAreaTest(SimpleTestCase):
    """An area on the 3D floor: the same outline, colour and way in as on the plan, in millimetres."""

    def area(self, value):
        from types import SimpleNamespace

        from netbox_spatial_lens.geometry import PlacedArea

        return PlacedArea(
            placement=SimpleNamespace(pk=5),
            location=SimpleNamespace(pk=7, name='TCU1/223 (MDC-TC)'),
            points=[[0, 0], [100, 0], [100, 50], [0, 50]],
            value=value,
            url='/plugins/spatial-lens/floors/9/',
            area_facts=[('Racks', '192')],
        )

    def test_the_outline_and_its_centre_are_in_millimetres(self):
        from netbox_spatial_lens.colouring import NO_READING
        from netbox_spatial_lens.floor_scene import SceneArea

        entry = SceneArea(self.area(NO_READING), coloured=False).as_json()
        self.assertEqual(entry['points'], [[0.0, 0.0], [1000.0, 0.0], [1000.0, 500.0], [0.0, 500.0]])
        self.assertEqual(entry['centre'], [500.0, 250.0])
        self.assertEqual(entry['url'], '/plugins/spatial-lens/floors/9/')
        # Drawn without a colouring, an area has no colour of its own to wear.
        self.assertEqual(entry['colour'], '')

    def test_a_coloured_area_carries_its_reading(self):
        from netbox_spatial_lens.colouring import Reading
        from netbox_spatial_lens.floor_scene import SceneArea

        entry = SceneArea(self.area(Reading('39% used', colour='#4c9f70')), coloured=True).as_json()
        self.assertEqual(entry['colour'], '#4c9f70')
        self.assertFalse(entry['faint'])
        self.assertEqual(entry['value'], '39% used')
        self.assertIn(['Racks', '192'], entry['facts'])

    def test_a_coloured_area_with_no_data_is_grey_and_faint_as_on_the_plan(self):
        from netbox_spatial_lens.colouring import NO_READING
        from netbox_spatial_lens.floor_scene import SceneArea
        from netbox_spatial_lens.palette import NO_DATA

        entry = SceneArea(self.area(NO_READING), coloured=True).as_json()
        # It used to be left without a colour and came out in the plain area blue in 3D only.
        self.assertEqual(entry['colour'], NO_DATA)
        self.assertTrue(entry['faint'])
