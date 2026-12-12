"""
A location on a floor: which ones a plan may show, and what the drawing makes of them.
"""

import json
import re
from decimal import Decimal

from dcim.models import Location, Site
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.areas import build_areas
from netbox_spatial_lens.choices import MeasurementUnitChoices
from netbox_spatial_lens.forms import LocationPlacementForm
from netbox_spatial_lens.models import Floor, LocationPlacement
from netbox_spatial_lens.tests.base import LensTestCase, grant, make_floor, make_rack, place, rectangle_outline


def bind(floor, location):
    floor.site, floor.location = None, location
    floor.save()
    return floor


class CampusTestCase(LensTestCase):
    """A site plan, a building with two storeys, and a room on the ground floor."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.building = Location.objects.create(site=cls.site, name='Tower', slug='tower')
        cls.ground = Location.objects.create(site=cls.site, name='G', slug='g', parent=cls.building)
        cls.upper = Location.objects.create(site=cls.site, name='1', slug='1', parent=cls.building)
        cls.room = Location.objects.create(site=cls.site, name='MDC', slug='mdc', parent=cls.ground)
        cls.other = Location.objects.create(site=cls.site, name='Main building', slug='main')
        cls.site_plan = make_floor(cls.site, name='Campus plan', width=600, depth=400)
        cls.section = bind(make_floor(cls.site, name='Section', width=100, depth=30), cls.building)

    def area(self, floor, location, x=0, y=0, width=1000, depth=1000):
        return LocationPlacement(floor=floor, location=location, points=rectangle_outline(x, y, width, depth))


class LocationPlacementRulesTest(CampusTestCase):
    def test_a_building_on_the_plan_of_its_site_is_accepted(self):
        self.area(self.site_plan, self.building).full_clean()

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
            self.area(self.site_plan, stranger).full_clean()

    def test_an_outline_off_the_floor_is_refused(self):
        with self.assertRaises(ValidationError) as caught:
            self.area(self.section, self.ground, x=9500).full_clean()
        self.assertIn('points', caught.exception.error_dict)

    def test_a_location_is_drawn_once_on_a_floor(self):
        self.area(self.site_plan, self.building).save()
        with self.assertRaises(ValidationError):
            self.area(self.site_plan, self.building).full_clean()


class LocationPlacementFormTest(CampusTestCase):
    def test_the_form_offers_the_floors_and_locations_of_one_site(self):
        # Every location in NetBox was offered, and one of another site was refused only on save.
        form = LocationPlacementForm()
        for name in ('floor', 'location'):
            params = json.loads(form.fields[name].widget.attrs['data-dynamic-params'])
            self.assertEqual(params, [{'fieldName': 'site', 'queryParam': 'site_id'}])

    def test_the_site_is_the_one_of_the_floor_the_placement_is_on(self):
        # The section is bound to the building, so the site comes through its location.
        placement = self.area(self.section, self.ground)
        placement.save()
        self.assertEqual(LocationPlacementForm(instance=placement).initial['site'], self.site.pk)
        self.assertEqual(LocationPlacementForm(initial={'floor': str(self.section.pk)}).initial['site'], self.site.pk)


class BuildAreasTest(CampusTestCase):
    def setUp(self):
        self.on_site_plan = self.area(self.site_plan, self.building)
        self.on_site_plan.save()
        self.area(self.site_plan, self.other, x=2000).save()

    def test_a_click_on_a_location_with_one_floor_opens_that_floor(self):
        storey = bind(make_floor(self.site, name='Ground plan'), self.ground)
        self.area(self.section, self.ground).save()
        (area,) = build_areas([self.section])[self.section.pk]
        self.assertEqual(area.url, storey.get_absolute_url())

    def test_a_click_on_a_location_with_several_floors_or_none_opens_its_tab(self):
        # The building has its section; a second plan makes two.
        bind(make_floor(self.site, name='Second plan'), self.building)
        areas = {a.location.pk: a for a in build_areas([self.site_plan])[self.site_plan.pk]}
        self.assertEqual(areas[self.building.pk].url, reverse('dcim:location_lens', args=[self.building.pk]))
        self.assertEqual(areas[self.other.pk].url, reverse('dcim:location_lens', args=[self.other.pk]))

    def test_the_racks_under_a_location_are_those_in_it_and_in_every_location_under_it(self):
        make_rack(self.site, name='In room', location=self.room)
        make_rack(self.site, name='Upstairs', location=self.upper)
        make_rack(self.site, name='Elsewhere', location=self.other)
        self.area(self.section, self.ground).save()
        (building,) = [a for a in build_areas([self.site_plan])[self.site_plan.pk] if a.location == self.building]
        (ground,) = build_areas([self.section])[self.section.pk]
        self.assertIn(('Racks', '2'), building.facts)
        self.assertIn(('Racks', '1'), ground.facts)

    def test_the_card_counts_the_floors_under_a_location_as_it_counts_its_racks(self):
        bind(make_floor(self.site, name='Ground plan'), self.ground)
        bind(make_floor(self.site, name='MDC plan'), self.room)
        bind(make_floor(self.site, name='Main plan'), self.other)
        areas = {a.location.pk: a for a in build_areas([self.site_plan])[self.site_plan.pk]}
        # The section and the plans of a storey and a room under the building; the click still opens the section.
        self.assertIn(('Floors', '3'), areas[self.building.pk].facts)
        self.assertEqual(areas[self.building.pk].url, self.section.get_absolute_url())
        self.assertIn(('Floors', '1'), areas[self.other.pk].facts)

    def test_the_card_counts_the_racks_the_reader_may_see(self):
        make_rack(self.site, name='Seen', location=self.room)
        hidden = make_rack(self.site, name='Hidden', location=self.room)
        user = create_test_user()
        grant(user, 'dcim.rack', constraints={'name': 'Seen'})
        grant(user, 'netbox_spatial_lens.locationplacement')
        from dcim.models import Rack

        areas = build_areas([self.site_plan], racks=Rack.objects.restrict(user, 'view'), user=user)
        (building,) = [a for a in areas[self.site_plan.pk] if a.location.pk == self.building.pk]
        self.assertIn(('Racks', '1'), building.facts)
        self.assertNotIn(hidden.name, str(building.facts))

    def test_a_location_the_reader_may_not_see_is_not_drawn(self):
        user = create_test_user()
        grant(user, 'dcim.location', constraints={'name': 'Tower'})
        grant(user, 'netbox_spatial_lens.locationplacement')
        areas = build_areas([self.site_plan], locations=Location.objects.restrict(user, 'view'), user=user)
        self.assertEqual([a.location.name for a in areas[self.site_plan.pk]], ['Tower'])

    def test_a_placement_the_reader_may_not_view_is_not_drawn(self):
        user = create_test_user()
        grant(user, 'dcim.location')
        grant(user, 'netbox_spatial_lens.locationplacement', constraints={'location__name': 'Main building'})
        areas = build_areas([self.site_plan], locations=Location.objects.restrict(user, 'view'), user=user)
        self.assertEqual([a.location.name for a in areas[self.site_plan.pk]], ['Main building'])

    def test_the_cost_does_not_grow_with_the_areas(self):
        def cost():
            with CaptureQueriesContext(connection) as captured:
                build_areas([self.site_plan, self.section])
            return len(captured.captured_queries)

        before = cost()
        for n in range(4):
            loc = Location.objects.create(site=self.site, name=f'Building {n}', slug=f'b{n}')
            make_rack(self.site, name=f'R{n}', location=loc)
            self.area(self.site_plan, loc, x=n * 100).save()
        self.assertEqual(cost(), before)


class AreaPagesTest(CampusTestCase):
    """The floor page and the editor with locations on a plan."""

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        self.area(self.site_plan, self.building).save()

    def test_a_plan_with_no_racks_draws_its_areas(self):
        response = self.client.get(self.site_plan.get_absolute_url())
        self.assertContains(response, 'class="lens-area')
        self.assertContains(response, f'href="{self.section.get_absolute_url()}"')
        # No racks, so no 3D room to switch to, and the help says nothing of one.
        self.assertNotContains(response, 'data-lens-floor-view="3d"')
        self.assertNotContains(response, 'In 3D')

    def test_a_plan_with_no_racks_offers_no_control_for_racks(self):
        # Nothing on it to cable or to find by asset tag, so no control there pretends otherwise.
        response = self.client.get(self.site_plan.get_absolute_url() + '?runs=1')
        for control in ('Colour the racks by', 'Cable runs', 'asset tag', 'Cabling'):
            self.assertNotContains(response, control)
        # Its areas are what it colours, and the exported image names the colouring they wear.
        self.assertContains(response, 'Colour the locations by')
        self.assertContains(response, f'data-lens-colouring="{response.context["colouring"].label}"')

    def test_the_3d_floor_lays_its_areas_under_the_racks(self):
        hall = bind(make_floor(self.site, name='Ground hall', width=20, depth=10), self.ground)
        place(hall, make_rack(self.site, name='G1', location=self.ground))
        self.area(hall, self.room, width=500, depth=500).save()
        config = self.client.get(hall.get_absolute_url()).context['floor3d_config']
        self.assertEqual(len(config['scene']['areas']), 1)

    def test_the_plan_breaks_a_long_name_and_ties_one_that_does_not_fit_to_its_area(self):
        # On a plan 600 m wide a letter is about 4.7 m: "Main building" needs two lines in 60 m,
        # and "Tower" does not fit in its 10 m at all.
        self.area(self.site_plan, self.other, x=20000, width=6000, depth=3000).save()
        response = self.client.get(self.site_plan.get_absolute_url())
        self.assertContains(response, '>Main</tspan>')
        self.assertContains(response, '>building</tspan>')
        self.assertContains(response, 'class="lens-area-leader"', count=1)
        # Only that name is marked to answer the pointer for its area, since it does not stand on it.
        self.assertContains(response, 'class="lens-area-label lens-area-label--beside"', count=1)

    def test_a_name_keeps_off_the_racks_on_every_page_that_draws_it(self):
        # A rack in the middle of "Main building": its name moves off it, still inside the area.
        self.area(self.site_plan, self.other, x=20000, width=10000, depth=4000).save()
        place(self.site_plan, make_rack(self.site, name='R1'), x=25000, y=2000)
        rack = (24970, 1950, 25030, 2050)
        pages = {
            'floor': (self.site_plan.get_absolute_url(), lambda c: c['areas']),
            'editor': (
                reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.site_plan.pk]),
                lambda c: c['areas'],
            ),
            'site': (
                reverse('dcim:site_lens', args=[self.site.pk]),
                lambda c: [a for card in c['index'].plans for a in card.areas],
            ),
        }
        for page, (url, areas_of) in pages.items():
            with self.subTest(page):
                (area,) = [a for a in areas_of(self.client.get(url).context) if a.location == self.other]
                label = area.name_label
                self.assertIsNone(label.leader)
                x0, y0, x1, y1 = label.box
                self.assertFalse(x0 < rack[2] and rack[0] < x1 and y0 < rack[3] and rack[1] < y1, label.box)

    def test_the_editor_offers_the_buildings_not_yet_on_the_site_plan(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.site_plan.pk]))
        self.assertContains(response, f'data-lens-location="{self.other.pk}"')
        self.assertNotContains(response, f'data-lens-location="{self.building.pk}"')
        # A storey is not offered on the site plan: it goes on its building's section.
        self.assertNotContains(response, f'data-lens-location="{self.ground.pk}"')

    def test_the_editor_writes_its_note_for_an_empty_panel_while_locations_are_offered(self):
        # The editor moves locations in and out of the panel, so the stylesheet shows the note when the panel empties.
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.site_plan.pk]))
        self.assertContains(response, f'data-lens-location="{self.other.pk}"')
        self.assertContains(response, 'Every location under this plan is on it.')

    def open_editor_as_layout_reader(self, actions, constraints=None):
        """The site plan's editor for someone who lays racks out, with `actions` on location placements."""
        self.user.is_superuser = False
        self.user.save()
        for model in ('netbox_spatial_lens.floor', 'dcim.location', 'dcim.rack', 'dcim.device'):
            grant(self.user, model)
        grant(self.user, 'netbox_spatial_lens.rackplacement', actions=('view', 'change'))
        grant(self.user, 'netbox_spatial_lens.locationplacement', actions=actions, constraints=constraints)
        return self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.site_plan.pk]))

    def test_the_editor_does_not_offer_a_location_placed_out_of_the_readers_sight(self):
        # Offered again, it would be refused on save: a location is placed once on a floor.
        response = self.open_editor_as_layout_reader(('view', 'change'), constraints={'pk': 0})
        self.assertContains(response, f'data-lens-location="{self.other.pk}"')
        self.assertNotContains(response, f'data-lens-location="{self.building.pk}"')

    def test_the_editor_tells_its_script_that_a_reader_without_add_and_delete_may_do_neither(self):
        config = self.open_editor_as_layout_reader(('view', 'change')).context['areas_config']
        self.assertEqual((config['canAdd'], config['canDelete']), (False, False))

    def test_the_editor_sets_up_no_area_editing_for_a_reader_without_change(self):
        # Without the panel and its config the script leaves the areas alone, so a press on one pans the plan.
        response = self.open_editor_as_layout_reader(('view',))
        self.assertNotContains(response, 'data-lens-areas')
        self.assertNotContains(response, 'lens-areas-config')

    def test_the_editor_hands_the_outline_rules_to_its_script(self):
        from netbox_spatial_lens.geometry import MAX_OUTLINE_CORNERS

        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.site_plan.pk]))
        self.assertEqual(response.context['areas_config']['maxCorners'], MAX_OUTLINE_CORNERS)

    def test_a_new_area_fits_on_a_floor_narrower_than_a_metre(self):
        closet = make_floor(self.site, name='Closet', width=Decimal('0.5'), depth=Decimal('0.4'))
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[closet.pk]))
        self.assertLessEqual(response.context['areas_config']['side'], 40)

    def test_a_corner_the_editor_stops_at_the_far_wall_is_accepted(self):
        # The editor stops a corner at the width the page writes, to a tenth of a centimetre: 36.98 ft,
        # 1127.1504 cm, is written as 1127.2, as far past the wall as the rounding of any width in feet goes.
        hall = Floor.objects.create(
            name='Hall', site=self.site, width=Decimal('36.98'), depth=10, unit=MeasurementUnitChoices.FEET
        )
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[hall.pk]))
        wall = float(re.search(rf'data-floor-id="{hall.pk}"\s+data-width="([\d.]+)"', response.content.decode())[1])
        self.assertGreater(wall, hall.width_cm)
        outline = [[0, 0], [wall, 0], [wall, 100], [0, 100]]
        LocationPlacement(floor=hall, location=self.other, points=outline).full_clean()

    def test_the_site_page_draws_the_areas_on_the_thumbnail(self):
        response = self.client.get(reverse('dcim:site_lens', args=[self.site.pk]))
        self.assertContains(response, 'class="lens-area')

    def test_the_site_page_reads_one_query_for_the_areas_of_all_its_floors(self):
        # A thumbnail has no card and no link of its own, so the racks and floors under each area are not read.
        url = reverse('dcim:site_lens', args=[self.site.pk])
        make_rack(self.site, name='In room', location=self.room)
        self.area(self.section, self.ground).save()
        self.client.get(url)

        def cost():
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        with_areas = cost()
        LocationPlacement.objects.all().delete()
        self.assertEqual(with_areas, cost())

    def marker(self):
        """The site's marker on the world map, as the page hands it to the script."""
        self.site.latitude, self.site.longitude = 47.4, 8.5
        self.site.save()
        nodes = self.client.get(reverse('plugins:netbox_spatial_lens:world')).context['map_config']['nodes']
        return next(node for node in nodes if node['key'] == f'site:{self.site.pk}')

    def test_a_site_marker_opens_the_site_plan_that_draws_its_buildings(self):
        marker = self.marker()
        self.assertEqual((marker['url'], marker['action']), (self.site_plan.get_absolute_url(), 'Open the site plan'))

    def test_without_one_such_site_plan_a_site_marker_opens_its_rooms(self):
        # Two site plans with buildings leave the choice to the site's tab, as two rooms do.
        second = make_floor(self.site, name='Second plan', width=600, depth=400)
        self.area(second, self.other).save()
        self.assertEqual(self.marker()['url'], reverse('dcim:site_lens', args=[self.site.pk]))
        LocationPlacement.objects.all().delete()
        self.assertEqual(self.marker()['url'], reverse('dcim:site_lens', args=[self.site.pk]))

    def test_a_site_plan_whose_buildings_the_reader_may_not_view_is_not_the_way_in(self):
        self.user.is_superuser = False
        self.user.save()
        for model in ('dcim.site', 'netbox_spatial_lens.floor', 'netbox_spatial_lens.locationplacement'):
            grant(self.user, model)
        self.assertEqual(self.marker()['url'], reverse('dcim:site_lens', args=[self.site.pk]))

    def test_the_list_offers_no_bulk_edit(self):
        # An outline describes one location, so none is worth setting across several.
        response = self.client.get(reverse('plugins:netbox_spatial_lens:locationplacement_list'))
        self.assertContains(response, 'location-placements/delete/')
        self.assertNotContains(response, 'location-placements/edit/')

    def test_an_area_is_written_through_the_api(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list')
        response = self.client.post(
            url,
            {'floor': self.site_plan.pk, 'location': self.other.pk, 'points': [[0, 0], [100, 0], [100, 100]]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_the_api_refuses_an_outline_off_the_floor(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list')
        response = self.client.post(
            url,
            {'floor': self.site_plan.pk, 'location': self.other.pk, 'points': [[0, 0], [999999, 0], [0, 10]]},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_a_refusal_names_no_location_the_writer_may_not_view(self):
        # NetBox's API takes a location by its ID whatever the writer may view.
        elsewhere = Site.objects.create(name='Elsewhere', slug='elsewhere')
        stranger = Location.objects.create(site=elsewhere, name='Stranger', slug='stranger')
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.locationplacement', ('view', 'add'))
        grant(self.user, 'netbox_spatial_lens.floor')
        for floor, location, refusal in (
            (self.site_plan, stranger, 'This location is at another site than the floor.'),
            (self.section, self.other, 'This location is not inside the location of this floor.'),
        ):
            with self.subTest(location=location.name):
                response = self.client.post(
                    reverse('plugins-api:netbox_spatial_lens-api:locationplacement-list'),
                    {'floor': floor.pk, 'location': location.pk, 'points': [[0, 0], [10, 0], [10, 10]]},
                    content_type='application/json',
                )
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json(), {'location': [refusal]})


class StaleAreaTest(CampusTestCase):
    """A location or a floor moved after its area was drawn: the area no longer fits, so no page draws it."""

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)

    def drawn(self, floor, cards=True):
        return [area.location for area in build_areas([floor], cards=cards)[floor.pk]]

    def test_a_storey_moved_to_another_building_leaves_its_old_section(self):
        self.area(self.section, self.upper).save()
        self.upper.parent = self.other
        self.upper.save()
        self.assertEqual(self.drawn(self.section), [])
        self.assertEqual(self.drawn(self.section, cards=False), [])

    def test_a_storey_moved_back_is_drawn_again(self):
        # The placement is kept, so undoing the move undoes its effect.
        self.area(self.section, self.upper).save()
        self.upper.parent = self.other
        self.upper.save()
        self.upper.parent = self.building
        self.upper.save()
        self.assertEqual(self.drawn(self.section), [self.upper])

    def test_a_section_bound_to_another_building_draws_none_of_the_old_storeys(self):
        self.area(self.section, self.ground).save()
        bind(self.section, self.other)
        self.assertEqual(self.drawn(self.section), [])

    def test_a_building_moved_to_another_site_leaves_the_site_plan(self):
        self.area(self.site_plan, self.other).save()
        self.other.site = Site.objects.create(name='Elsewhere', slug='elsewhere')
        self.other.save()
        self.assertEqual(self.drawn(self.site_plan), [])

    def test_the_floor_page_and_the_editor_leave_a_stale_area_out(self):
        self.area(self.section, self.upper).save()
        self.upper.parent = self.other
        self.upper.save()
        for url in (
            self.section.get_absolute_url(),
            reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.section.pk]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).context['areas'], [])

    def test_a_site_plan_whose_only_building_moved_away_is_not_the_way_in(self):
        self.area(self.site_plan, self.other).save()
        self.other.site = Site.objects.create(name='Elsewhere', slug='elsewhere')
        self.other.save()
        self.site.latitude, self.site.longitude = 47.4, 8.5
        self.site.save()
        nodes = self.client.get(reverse('plugins:netbox_spatial_lens:world')).context['map_config']['nodes']
        marker = next(node for node in nodes if node['key'] == f'site:{self.site.pk}')
        self.assertNotEqual(marker['url'], self.site_plan.get_absolute_url())
