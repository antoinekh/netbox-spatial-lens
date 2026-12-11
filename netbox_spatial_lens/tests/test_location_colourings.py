"""
The colourings of the locations on a floor: a building reads what is in all its storeys.
"""

import re
from types import SimpleNamespace
from unittest import mock

from dcim.models import Location, Rack, RackRole
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from tenancy.models import Tenant

from netbox_spatial_lens import rack_colourings
from netbox_spatial_lens.areas import build_areas, racks_under
from netbox_spatial_lens.colouring import NO_READING, Level, Reading, registry
from netbox_spatial_lens.floor_scene import SceneArea
from netbox_spatial_lens.geometry import PlacedArea
from netbox_spatial_lens.models import LocationPlacement
from netbox_spatial_lens.palette import NO_DATA
from netbox_spatial_lens.tests.base import (
    LensTestCase,
    make_device,
    make_floor,
    make_rack,
    power_feed,
    rectangle_outline,
)


def superuser():
    """A reader who may see everything, so the pages draw all there is."""
    from utilities.testing import create_test_user

    user = create_test_user()
    user.is_superuser = True
    user.save()
    return user


def read_whole(racks) -> list:
    """What `context.racks` promises is loaded with each rack, read off every one."""
    return [(rack.role, rack.tenant, rack.location) for rack in racks]


class LocationLevelTest(SimpleTestCase):
    def test_the_locations_level_offers_its_built_ins_and_opens_on_space(self):
        names = [colouring.name for colouring in registry.all(Level.LOCATIONS)]
        self.assertEqual(names, ['space', 'power', 'status', 'tenant'])
        self.assertEqual(registry.resolve(Level.LOCATIONS, None).name, 'space')


class LocationColouringTest(LensTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.building = Location.objects.create(site=cls.site, name='Tower', slug='tower')
        cls.ground = Location.objects.create(site=cls.site, name='G', slug='g', parent=cls.building)
        cls.upper = Location.objects.create(site=cls.site, name='1', slug='1', parent=cls.building)
        cls.empty = Location.objects.create(site=cls.site, name='Car park', slug='car-park')
        # 10U of 40 on the ground floor, nothing in 20 upstairs.
        cls.ground_rack = make_rack(cls.site, name='G1', u_height=40, location=cls.ground)
        make_device(cls.site, cls.ground_rack, 'server', cls.role, cls.manufacturer, position=1, u_height=10)
        cls.upper_rack = make_rack(cls.site, name='Upstairs 1', u_height=20, location=cls.upper)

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

    def test_a_colouring_reads_the_role_tenant_and_location_of_its_racks_without_a_query(self):
        # Documented as loaded, so a colouring of another plugin that reads them costs no query per rack.
        Rack.objects.filter(pk=self.ground_rack.pk).update(
            role=RackRole.objects.create(name='Hot aisle', slug='hot-aisle'),
            tenant=Tenant.objects.create(name='Broadcast', slug='broadcast'),
        )
        racks = racks_under([self.building], Rack.objects.all())[self.building.pk]
        with self.assertNumQueries(0):
            read_whole(racks)

    def test_a_walk_measures_only_the_racks_not_measured_yet(self):
        # An area holds the racks of the layout, already measured, and others, which alone are left to read.
        measured, other = Rack.objects.get(pk=self.ground_rack.pk), Rack.objects.get(pk=self.upper_rack.pk)
        rack_colourings.floor_space_utilisation([measured])
        walk = rack_colourings._floor_space_utilisation
        with mock.patch.object(rack_colourings, '_floor_space_utilisation', wraps=walk) as walked:
            rack_colourings.floor_space_utilisation([measured, other])
        self.assertEqual(walked.call_args.args[0], [other])


class FloorAreaColouringTest(LensTestCase):
    """On a floor with racks, an area's outline wears the colouring the page shows, so it agrees with the legend."""

    @classmethod
    def setUpTestData(cls):
        from netbox_spatial_lens.models import LocationPlacement
        from netbox_spatial_lens.tests.base import make_floor, place

        super().setUpTestData()
        storey = Location.objects.create(site=cls.site, name='G', slug='g')
        room = Location.objects.create(site=cls.site, name='Room', slug='room', parent=storey)
        cls.floor = make_floor(cls.site, name='Ground plan', width=20, depth=10)
        cls.floor.site, cls.floor.location = None, storey
        cls.floor.save()
        # No feed, so the default Power has nothing to say and the page falls back.
        rack = make_rack(cls.site, name='R1', u_height=40, location=room)
        make_device(cls.site, rack, 'server', cls.role, cls.manufacturer, position=1, u_height=10)
        place(cls.floor, rack, x=500, y=500)
        LocationPlacement.objects.create(floor=cls.floor, location=room, points=rectangle_outline(0, 0, 1000, 1000))

    def setUp(self):
        from utilities.testing import create_test_user

        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)

    def test_the_racks_under_an_area_come_with_their_role_tenant_and_location(self):
        Rack.objects.update(role=RackRole.objects.create(name='Hot aisle', slug='hot-aisle'))
        (area,) = build_areas([self.floor])[self.floor.pk]
        with self.assertNumQueries(0):
            read_whole(area.racks)

    def test_the_areas_follow_the_colouring_the_page_falls_back_to(self):
        response = self.client.get(self.floor.get_absolute_url())
        shown = response.context['colouring']
        self.assertNotEqual(shown.name, 'power')
        (area,) = response.context['areas']
        expected = registry.get(Level.LOCATIONS, shown.name)
        if expected is None:
            self.assertFalse(response.context['colouring_areas'])
        else:
            self.assertEqual(
                area.label,
                expected.evaluate([area.location], racks={area.location.pk: area.racks})[area.location.pk].label,
            )

    def test_among_racks_an_area_shows_its_reading_in_its_outline_only(self):
        # The racks are what this floor shows, and a filled area would tint their colours.
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=space')
        self.assertContains(response, 'class="lens-area lens-area--coloured lens-area--outlined"')

    def test_an_area_among_racks_holds_the_racks_of_the_layout(self):
        # The same objects carry what the racks' colouring measured, so nothing is read for them twice.
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=space')
        (area,) = response.context['areas']
        (placed,) = response.context['placed_racks']
        self.assertIs(area.racks[0], placed.rack)

    def test_an_area_among_racks_costs_no_more_under_space_than_under_role(self):
        # Role colours no area, so any difference would be Space walked a second time over the area's racks.
        def cost(colour):
            url = f'{self.floor.get_absolute_url()}?colour={colour}'
            self.client.get(url)
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        with_area = {colour: cost(colour) for colour in ('space', 'role')}
        LocationPlacement.objects.all().delete()
        without = {colour: cost(colour) for colour in ('space', 'role')}
        self.assertEqual(with_area['space'] - without['space'], with_area['role'] - without['role'])


class SitePlanThumbnailTest(LensTestCase):
    """The site page's toolbar colours racks, so a coloured building on a thumbnail would read as that colouring."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        tower = Location.objects.create(site=cls.site, name='Tower', slug='tower')
        # A quarter full and fed by nothing: Space has a reading, Power has none.
        rack = make_rack(cls.site, name='T1', u_height=40, location=tower)
        make_device(cls.site, rack, 'server', cls.role, cls.manufacturer, position=1, u_height=10)
        cls.site_plan = make_floor(cls.site, name='Site plan', width=20, depth=10)
        LocationPlacement.objects.create(floor=cls.site_plan, location=tower, points=rectangle_outline(0, 0, 900, 900))
        # Nothing stands in the car park, so neither Space nor Power has anything to say of it.
        car_park = Location.objects.create(site=cls.site, name='Car park', slug='car-park')
        cls.yard = make_floor(cls.site, name='Yard plan', width=20, depth=10)
        LocationPlacement.objects.create(floor=cls.yard, location=car_park, points=rectangle_outline(0, 0, 900, 900))
        cls.site_page = reverse('dcim:site_lens', args=[cls.site.pk])

    def setUp(self):
        self.client.force_login(superuser())

    def area_on(self, url, name):
        """The opening tag of the area named `name` on the page at `url`."""
        html = self.client.get(url).content.decode()
        (tag,) = re.findall(rf'<g class="lens-area[^"]*"[^>]*data-name="{name}"[^>]*>', html)
        return tag

    def test_a_plan_of_buildings_opens_on_space(self):
        self.assertIn('used', self.area_on(self.site_plan.get_absolute_url(), 'Tower'))

    def test_the_thumbnails_leave_their_areas_plain(self):
        tag = self.area_on(self.site_page, 'Tower')
        self.assertIn('class="lens-area"', tag)
        self.assertIn('data-value=""', tag)

    def test_a_plan_whose_default_has_no_reading_opens_on_the_first_that_has_one(self):
        response = self.client.get(self.yard.get_absolute_url())
        self.assertEqual(response.context['colouring'].name, 'status')
        self.assertContains(response, 'Space has no data on this floor.')
        # A colouring the reader names is kept, reading or not.
        named = self.client.get(f'{self.yard.get_absolute_url()}?colour=space')
        self.assertEqual(named.context['colouring'].name, 'space')
        self.assertIsNone(named.context['silent_colouring'])


class SitePlanColouringLinkTest(LensTestCase):
    """On a plan with no racks the toolbar colours the areas, so another colouring drops the areas' legend bands."""

    @classmethod
    def setUpTestData(cls):
        from netbox_spatial_lens.models import LocationPlacement
        from netbox_spatial_lens.tests.base import make_floor

        super().setUpTestData()
        building = Location.objects.create(site=cls.site, name='Building', slug='building')
        cls.floor = make_floor(cls.site, name='Site plan', width=20, depth=10)
        LocationPlacement.objects.create(floor=cls.floor, location=building, points=rectangle_outline(0, 0, 1000, 1000))

    def setUp(self):
        from utilities.testing import create_test_user

        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)

    def test_the_legend_explains_the_areas_and_picks_them_out(self):
        response = self.client.get(self.floor.get_absolute_url())
        self.assertContains(response, 'data-lens-filter="areas"')
        self.assertContains(response, 'Click legend bands to filter')

    def test_a_building_with_no_reading_is_drawn_as_coloured_and_faint(self):
        # It has no racks, so no space to read: grey and faint, and filled, since the areas are what this plan shows.
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=space')
        self.assertContains(response, 'class="lens-area lens-area--coloured lens-area--nodata"')

    def test_a_location_colouring_drops_the_area_bands(self):
        response = self.client.get(self.floor.get_absolute_url())
        self.assertEqual(response.context['legend_group'], 'areas')
        links = re.findall(r'<a href="\?colour=[^"]*"[^>]*>', response.content.decode())
        self.assertEqual(len(links), len(response.context['colourings']))
        for link in links:
            self.assertIn('data-lens-keep-state', link)
            self.assertIn('data-lens-drop-bands="areas"', link)


class SceneAreaReadingTest(SimpleTestCase):
    """What the 3D floor is told of an area's reading, which it draws as the plan does."""

    def scene(self, value, filled=True):
        location = SimpleNamespace(pk=7, name='Room 101')
        placement = SimpleNamespace(pk=5, location=location, points=rectangle_outline(0, 0, 100, 50))
        area = PlacedArea(placement=placement, value=value, filled=filled, facts=[('Racks', '192')])
        return SceneArea(area).as_json()

    def test_an_area_no_colouring_reaches_has_no_colour_of_its_own(self):
        entry = self.scene(None)
        self.assertEqual((entry['colour'], entry['fill'], entry['value']), ('', '', ''))
        self.assertTrue(entry['faint'])

    def test_a_coloured_area_carries_its_reading(self):
        entry = self.scene(Reading('39% used', colour='#4c9f70'))
        self.assertEqual((entry['colour'], entry['fill'], entry['value']), ('#4c9f70', '#4c9f70', '39% used'))
        self.assertFalse(entry['faint'])
        self.assertIn(['Racks', '192'], entry['facts'])

    def test_a_coloured_area_with_no_data_is_grey_and_faint_as_on_the_plan(self):
        entry = self.scene(NO_READING)
        # Grey, as a rack the colouring has no reading for is.
        self.assertEqual((entry['colour'], entry['fill']), (NO_DATA, NO_DATA))
        self.assertTrue(entry['faint'])

    def test_among_racks_a_reading_colours_the_outline_and_leaves_the_fill_faint(self):
        # The racks are what that floor shows, and a filled area would tint their colours.
        entry = self.scene(Reading('39% used', colour='#4c9f70'), filled=False)
        self.assertEqual((entry['colour'], entry['fill'], entry['outline']), ('#4c9f70', '', '#4c9f70'))
        self.assertTrue(entry['faint'])

    def test_only_a_reading_draws_the_outline_in_its_colour(self):
        # A grey outline would vanish on a light drawing in the dark theme; the highlight, '', stays in sight in both.
        cases = ((Reading('39% used', colour='#4c9f70'), '#4c9f70'), (NO_READING, ''), (None, ''))
        for value, outline in cases:
            with self.subTest(value=value):
                self.assertEqual(self.scene(value)['outline'], outline)

    def test_a_reading_with_no_data_dashes_the_outline_as_on_the_plan(self):
        # A reader who turns to 3D must still tell a room with no data from one that has some.
        cases = ((Reading('39% used', colour='#4c9f70'), False), (NO_READING, True), (None, False))
        for value, dashed in cases:
            for filled in (True, False):
                with self.subTest(value=value, filled=filled):
                    self.assertIs(self.scene(value, filled=filled)['dashed'], dashed)
