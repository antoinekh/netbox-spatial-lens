"""
A location on a floor: which ones a plan may show, and what the drawing makes of them.
"""

from dcim.models import Location, Site
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.areas import build_areas, racks_under
from netbox_spatial_lens.geometry import rectangle_outline
from netbox_spatial_lens.models import LocationPlacement
from netbox_spatial_lens.tests.base import LensTestCase, grant, make_floor, make_rack


def bind(floor, location):
    floor.site, floor.location = None, location
    floor.save()
    return floor


class CampusTestCase(LensTestCase):
    """A site plan, a building with two storeys, and a room on the ground floor."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.building = Location.objects.create(site=cls.site, name='Technik Center', slug='tc')
        cls.ground = Location.objects.create(site=cls.site, name='EG', slug='eg', parent=cls.building)
        cls.upper = Location.objects.create(site=cls.site, name='1.OG', slug='og1', parent=cls.building)
        cls.room = Location.objects.create(site=cls.site, name='MDC', slug='mdc', parent=cls.ground)
        cls.other = Location.objects.create(site=cls.site, name='Hauptgebäude', slug='hg')
        cls.areal = make_floor(cls.site, name='Areal', width=600, depth=400)
        cls.section = bind(make_floor(cls.site, name='Section', width=100, depth=30), cls.building)

    def area(self, floor, location, x=0, y=0, width=1000, depth=1000):
        return LocationPlacement(floor=floor, location=location, points=rectangle_outline(x, y, width, depth))


class LocationPlacementRulesTest(CampusTestCase):
    def test_a_building_on_the_plan_of_its_site_is_accepted(self):
        self.area(self.areal, self.building).full_clean()

    def test_a_storey_on_the_section_of_its_building_is_accepted(self):
        self.area(self.section, self.ground).full_clean()

    def test_a_room_deeper_down_is_accepted_too(self):
        self.area(self.section, self.room).full_clean()

    def test_the_building_itself_is_not_drawn_on_its_own_section(self):
        with self.assertRaises(ValidationError) as caught:
            self.area(self.section, self.building).full_clean()
        self.assertIn('location', caught.exception.error_dict)

    def test_another_building_is_not_drawn_on_this_one(self):
        with self.assertRaises(ValidationError):
            self.area(self.section, self.other).full_clean()

    def test_a_location_of_another_site_is_refused(self):
        elsewhere = Site.objects.create(name='Elsewhere', slug='elsewhere')
        stranger = Location.objects.create(site=elsewhere, name='Stranger', slug='stranger')
        with self.assertRaises(ValidationError):
            self.area(self.areal, stranger).full_clean()

    def test_an_outline_off_the_floor_is_refused(self):
        with self.assertRaises(ValidationError) as caught:
            self.area(self.section, self.ground, x=9500).full_clean()
        self.assertIn('points', caught.exception.error_dict)

    def test_a_location_is_drawn_once_on_a_floor(self):
        self.area(self.areal, self.building).save()
        with self.assertRaises(ValidationError):
            self.area(self.areal, self.building).full_clean()


class BuildAreasTest(CampusTestCase):
    def setUp(self):
        self.on_areal = self.area(self.areal, self.building)
        self.on_areal.save()
        self.area(self.areal, self.other, x=2000).save()

    def test_a_click_on_a_location_with_one_floor_opens_that_floor(self):
        storey = bind(make_floor(self.site, name='EG plan'), self.ground)
        self.area(self.section, self.ground).save()
        (area,) = build_areas([self.section], None)[self.section.pk]
        self.assertEqual(area.url, storey.get_absolute_url())

    def test_a_click_on_a_location_with_several_floors_or_none_opens_its_tab(self):
        # The building has its section; a second plan makes two.
        bind(make_floor(self.site, name='Second plan'), self.building)
        areas = {a.location.pk: a for a in build_areas([self.areal], None)[self.areal.pk]}
        self.assertEqual(areas[self.building.pk].url, reverse('dcim:location_lens', args=[self.building.pk]))
        self.assertEqual(areas[self.other.pk].url, reverse('dcim:location_lens', args=[self.other.pk]))

    def test_the_racks_under_a_location_are_those_in_it_and_in_every_location_under_it(self):
        in_room = make_rack(self.site, name='In room', location=self.room)
        upstairs = make_rack(self.site, name='Upstairs', location=self.upper)
        make_rack(self.site, name='Elsewhere', location=self.other)
        under = racks_under([self.building, self.ground])
        self.assertEqual({rack.pk for rack in under[self.building.pk]}, {in_room.pk, upstairs.pk})
        self.assertEqual({rack.pk for rack in under[self.ground.pk]}, {in_room.pk})

    def test_the_card_counts_the_racks_the_reader_may_see(self):
        make_rack(self.site, name='Seen', location=self.room)
        hidden = make_rack(self.site, name='Hidden', location=self.room)
        user = create_test_user()
        grant(user, 'dcim.rack', constraints={'name': 'Seen'})
        grant(user, 'netbox_spatial_lens.locationplacement')
        from dcim.models import Rack

        areas = build_areas([self.areal], None, racks=Rack.objects.restrict(user, 'view'), user=user)
        (building,) = [a for a in areas[self.areal.pk] if a.location.pk == self.building.pk]
        self.assertIn(('Racks', '1'), building.facts)
        self.assertNotIn(hidden.name, str(building.facts))

    def test_a_location_the_reader_may_not_see_is_not_drawn(self):
        user = create_test_user()
        grant(user, 'dcim.location', constraints={'name': 'Technik Center'})
        grant(user, 'netbox_spatial_lens.locationplacement')
        areas = build_areas([self.areal], None, locations=Location.objects.restrict(user, 'view'), user=user)
        self.assertEqual([a.location.name for a in areas[self.areal.pk]], ['Technik Center'])

    def test_a_placement_the_reader_may_not_view_is_not_drawn(self):
        user = create_test_user()
        grant(user, 'dcim.location')
        grant(user, 'netbox_spatial_lens.locationplacement', constraints={'location__name': 'Hauptgebäude'})
        areas = build_areas([self.areal], None, locations=Location.objects.restrict(user, 'view'), user=user)
        self.assertEqual([a.location.name for a in areas[self.areal.pk]], ['Hauptgebäude'])

    def test_the_cost_does_not_grow_with_the_areas(self):
        def cost():
            with CaptureQueriesContext(connection) as captured:
                build_areas([self.areal, self.section], None)
            return len(captured.captured_queries)

        before = cost()
        for n in range(4):
            loc = Location.objects.create(site=self.site, name=f'Building {n}', slug=f'b{n}')
            make_rack(self.site, name=f'R{n}', location=loc)
            self.area(self.areal, loc, x=n * 100).save()
        self.assertEqual(cost(), before)


class AreaPagesTest(CampusTestCase):
    """The floor page, the editor and the world map with locations on a plan."""

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        self.area(self.areal, self.building).save()

    def test_a_plan_with_no_racks_draws_its_areas(self):
        response = self.client.get(self.areal.get_absolute_url())
        self.assertContains(response, 'class="lens-area')
        self.assertContains(response, f'href="{self.section.get_absolute_url()}"')
        # No racks, so no 3D room to switch to, and the help says nothing of one.
        self.assertNotContains(response, 'data-lens-floor-view="3d"')
        self.assertNotContains(response, 'In 3D')

    def test_the_editor_offers_the_buildings_not_yet_on_the_site_plan(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.areal.pk]))
        self.assertContains(response, f'data-lens-location="{self.other.pk}"')
        self.assertNotContains(response, f'data-lens-location="{self.building.pk}"')
        # A storey is not offered on the site plan: it goes on its building's section.
        self.assertNotContains(response, f'data-lens-location="{self.ground.pk}"')

    def test_the_site_page_draws_the_areas_on_the_thumbnail(self):
        response = self.client.get(reverse('dcim:site_lens', args=[self.site.pk]))
        self.assertContains(response, 'class="lens-area')

    def test_a_site_with_a_site_plan_opens_it_from_the_map(self):
        self.site.latitude, self.site.longitude = 47.4, 8.5
        self.site.save()
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        node = next(n for n in response.context['world'].nodes if n.object_id == self.site.pk)
        self.assertEqual(node.url, self.areal.get_absolute_url())

    def test_the_map_does_not_lead_to_a_site_plan_whose_areas_the_reader_may_not_see(self):
        self.site.latitude, self.site.longitude = 47.4, 8.5
        self.site.save()
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'dcim.site')
        grant(self.user, 'netbox_spatial_lens.floor')
        # The one building on the site plan is Technik Center, which this reader may not view.
        grant(self.user, 'dcim.location', constraints={'name': 'Hauptgebäude'})
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        node = next(n for n in response.context['world'].nodes if n.object_id == self.site.pk)
        self.assertNotEqual(node.url, self.areal.get_absolute_url())

    def test_an_area_is_written_through_the_api(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list')
        response = self.client.post(
            url,
            {'floor': self.areal.pk, 'location': self.other.pk, 'points': [[0, 0], [100, 0], [100, 100]]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_the_api_refuses_an_outline_off_the_floor(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list')
        response = self.client.post(
            url,
            {'floor': self.areal.pk, 'location': self.other.pk, 'points': [[0, 0], [999999, 0], [0, 10]]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)


class SwitchedOffBackgroundTest(CampusTestCase):
    """
    A plan whose only drawing is switched off. It used to read "nothing is placed", which sent the
    reader looking for racks when the drawing was there and only hidden.
    """

    def setUp(self):
        from netbox_spatial_lens.models import FloorLayer

        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        FloorLayer.objects.create(
            floor=self.areal,
            name='Site plan',
            external_url='https://example.com/site.png',
            width=60000,
            height=40000,
            enabled=False,
        )

    def test_the_floor_says_its_background_is_switched_off(self):
        response = self.client.get(self.areal.get_absolute_url())
        self.assertContains(response, 'switched off')
        self.assertNotContains(response, 'Nothing is placed')

    def test_the_site_page_says_so_on_the_card(self):
        response = self.client.get(reverse('dcim:site_lens', args=[self.site.pk]))
        self.assertContains(response, 'switched off')
