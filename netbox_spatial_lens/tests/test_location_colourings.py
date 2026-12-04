"""
The colourings of the locations on a floor: a building reads what is in all its storeys.
"""

from dcim.models import Location, Rack
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext

from netbox_spatial_lens.areas import racks_under
from netbox_spatial_lens.colouring import Level, registry
from netbox_spatial_lens.tests.base import LensTestCase, make_device, make_rack, power_feed


class LocationLevelTest(SimpleTestCase):
    def test_the_locations_level_offers_its_built_ins_and_opens_on_space(self):
        names = [colouring.name for colouring in registry.all(Level.LOCATIONS)]
        self.assertEqual(names, ['space', 'power', 'status', 'tenant'])
        self.assertEqual(registry.resolve(Level.LOCATIONS, None).name, 'space')


class LocationColouringTest(LensTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.building = Location.objects.create(site=cls.site, name='Technik Center', slug='tc')
        cls.ground = Location.objects.create(site=cls.site, name='EG', slug='eg', parent=cls.building)
        cls.upper = Location.objects.create(site=cls.site, name='1.OG', slug='og1', parent=cls.building)
        cls.empty = Location.objects.create(site=cls.site, name='Tiefgarage', slug='tg')
        # 10U of 40 on the ground floor, nothing in 20 upstairs.
        cls.ground_rack = make_rack(cls.site, name='G1', u_height=40, location=cls.ground)
        make_device(cls.site, cls.ground_rack, 'server', cls.role, cls.manufacturer, position=1, u_height=10)
        cls.upper_rack = make_rack(cls.site, name='O1', u_height=20, location=cls.upper)

    def read(self, name, *locations):
        colouring = registry.get(Level.LOCATIONS, name)
        return colouring.evaluate(locations, racks=racks_under(locations, Rack.objects.all()))

    def test_a_building_reads_the_space_of_all_its_storeys(self):
        readings = self.read('space', self.building, self.ground)
        # The gauge goes through a percentage and back, so it is compared to the last few places.
        self.assertAlmostEqual(readings[self.building.pk].gauge, 10 / 60)
        self.assertAlmostEqual(readings[self.ground.pk].gauge, 10 / 40)

    def test_a_location_with_no_racks_is_no_data_rather_than_empty(self):
        readings = self.read('space', self.empty)
        self.assertFalse(readings[self.empty.pk].has_data)

    def test_power_is_summed_over_the_racks_with_a_feed(self):
        power_feed(self.ground_rack, name='feed-g')
        readings = self.read('power', self.building)
        self.assertTrue(readings[self.building.pk].has_data)

    def test_status_wears_the_colour_netbox_gives_it(self):
        readings = self.read('status', self.building)
        self.assertEqual(readings[self.building.pk].label, 'Active')

    def test_space_is_walked_once_for_every_location(self):
        def cost(*locations):
            racks = racks_under(locations, Rack.objects.all())
            with CaptureQueriesContext(connection) as captured:
                registry.get(Level.LOCATIONS, 'space').evaluate(locations, racks=racks)
            return len(captured.captured_queries)

        self.assertEqual(cost(self.building, self.ground, self.upper), cost(self.ground))
