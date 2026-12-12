"""
The pages render, and they tell the truth about what they could not answer.
"""

import copy
import re

from dcim.models import Site
from django.conf import settings
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from users.models import User
from utilities.testing import create_test_user

from netbox_spatial_lens.colouring import NO_READING, Colouring, Level, Reading, registry
from netbox_spatial_lens.models import Floor, FloorLayer
from netbox_spatial_lens.palette import NO_DATA, categorical_colour, distinct_colours
from netbox_spatial_lens.tests.base import (
    LensTestCase,
    cable,
    grant,
    make_device,
    make_floor,
    make_rack,
    place,
    power_feed,
)
from netbox_spatial_lens.world import build_world


class ViewTestCase(LensTestCase):
    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)


class FloorViewTest(ViewTestCase):
    def setUp(self):
        super().setUp()
        self.floor = make_floor(self.site)
        self.rack = make_rack(self.site)
        place(self.floor, self.rack)

    def test_the_exported_image_is_named_after_the_site_the_floor_and_the_colouring(self):
        response = self.client.get(self.floor.get_absolute_url(), {'colour': 'space'})
        self.assertContains(response, f'data-lens-title="{self.site.name} / {self.floor.name}"')
        self.assertContains(response, 'data-lens-colouring="Space"')

    def test_a_floor_in_a_location_still_names_its_site(self):
        # A floor binds to a site or to a location, never both, so a room in a location had a
        # dash where its site should be. The site is not in doubt; only how the floor reached
        # it is.
        from dcim.models import Location

        location = Location.objects.create(site=self.site, name='Row 1', slug='row-1')
        floor = make_floor(self.site, name='Row 1 floor')
        floor.site, floor.location = None, location
        floor.save()

        response = self.client.get(floor.get_absolute_url())
        self.assertContains(response, self.site.name)

    def test_an_unknown_colouring_falls_back_rather_than_failing(self):
        # A link carrying a colouring a later release removed should still open the floor.
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=no-such-thing')
        self.assertEqual(response.status_code, 200)

    def test_a_floor_with_no_data_says_so(self):
        # The honesty rule: a room of grey must read as "nobody recorded this", never as a
        # clean bill of health. The count sits in the legend beside the grey swatch.
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=cooling')
        self.assertContains(response, 'No data')
        self.assertContains(response, 'lens-legend__count')

    def test_the_no_data_band_is_listed_only_when_a_rack_falls_in_it(self):
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=space')
        self.assertNotContains(response, 'data-lens-band="lens:no-data"')
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=cooling')
        self.assertContains(response, 'data-lens-band="lens:no-data"')

    def test_a_default_colouring_with_no_data_gives_way_to_one_that_has_some(self):
        # The rack has no feed, so Power, the default, has nothing to say; it has a height, so
        # Space does.
        response = self.client.get(self.floor.get_absolute_url())
        self.assertEqual(response.context['colouring'].name, 'space')
        self.assertTrue(all(p.has_data for p in response.context['placed_racks']))
        self.assertContains(response, 'Power has no data on this floor.')

    def test_a_colouring_the_reader_named_is_kept_even_with_no_data(self):
        response = self.client.get(f'{self.floor.get_absolute_url()}?colour=power')
        self.assertEqual(response.context['colouring'].name, 'power')
        self.assertNotContains(response, 'has no data on this floor.')

    def test_a_default_colouring_with_data_is_kept(self):
        power_feed(self.rack)
        response = self.client.get(self.floor.get_absolute_url())
        self.assertEqual(response.context['colouring'].name, 'power')

    def test_the_floor_counts_the_racks_not_yet_placed(self):
        make_rack(self.site, name='R2')
        response = self.client.get(self.floor.get_absolute_url())
        self.assertEqual(response.context['unplaced_count'], 1)

    def test_a_rack_that_faces_down_the_plan_keeps_its_name_upright(self):
        from netbox_spatial_lens.models import RackPlacement

        response = self.client.get(self.floor.get_absolute_url())
        self.assertNotContains(response, 'transform="rotate(180)"')
        RackPlacement.objects.update(rotation=180)
        response = self.client.get(self.floor.get_absolute_url())
        self.assertContains(response, 'transform="rotate(180)"')

    def test_a_rack_links_inward_to_its_lens_tab(self):
        response = self.client.get(self.floor.get_absolute_url())
        self.assertContains(response, f'/dcim/racks/{self.rack.pk}/spatial-lens/')

    def test_the_editor_renders(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.assertEqual(response.status_code, 200)
        # Without a readable CSRF token every save comes back 403, because NetBox sets
        # CSRF_COOKIE_HTTPONLY and the script cannot read the cookie.
        self.assertContains(response, 'csrfmiddlewaretoken')


class LocaleTest(ViewTestCase):
    """
    A reader whose language writes a comma for the decimal mark gets the same drawing.
    """

    def setUp(self):
        super().setUp()
        self.floor = Floor.objects.create(name='Hall', site=self.site, width='12.5', depth=8)
        place(self.floor, make_rack(self.site), x='100.5', y=100)

    def french(self, url: str):
        return self.client.get(url, headers={'accept-language': 'fr'})

    def test_the_plan_is_drawn_with_decimal_points(self):
        response = self.french(self.floor.get_absolute_url())
        self.assertContains(response, 'translate(100.5 100.0)')
        self.assertContains(response, 'data-width="1250.0"')
        self.assertNotContains(response, 'translate(100,5')

    def test_the_editor_reads_the_room_with_decimal_points(self):
        response = self.french(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.assertContains(response, 'data-width="1250.0"')
        self.assertContains(response, 'data-x="100.5"')


class RackViewTest(ViewTestCase):
    def test_the_rack_can_be_looked_at_from_the_front_and_the_rear(self):
        rack = make_rack(self.site, u_height=10)
        make_device(self.site, rack, 'srv', self.role, self.manufacturer, interfaces=2)
        response = self.client.get(reverse('dcim:rack_lens', args=[rack.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-lens-view="front"')
        self.assertContains(response, 'data-lens-view="rear"')
        self.assertContains(response, f'data-lens-title="{self.site.name} / {rack.name}"')

    def test_a_rack_with_devices_offers_a_way_to_find_one(self):
        # The same box the floor has. Reading a name off a 48U cabinet by eye is the same
        # problem as reading one off a room of fifty cabinets.
        rack = make_rack(self.site, u_height=10)
        make_device(self.site, rack, 'srv', self.role, self.manufacturer)
        response = self.client.get(reverse('dcim:rack_lens', args=[rack.pk]))
        self.assertContains(response, 'data-lens-find')
        self.assertContains(response, 'Find a device')

    def test_an_empty_rack_offers_no_search(self):
        # Nothing to search, so the box would be a control that cannot do anything.
        rack = make_rack(self.site, u_height=10)
        response = self.client.get(reverse('dcim:rack_lens', args=[rack.pk]))
        self.assertNotContains(response, 'data-lens-find')


class RackCablingFinderTest(ViewTestCase):
    """
    The cabling list behind a filter, the way the map's site and circuit lists are.

    A top-of-rack switch puts thirty-odd rows in the cabling card, which is a list you scroll
    rather than one you read. The same control the map uses answers it: type to reach one, tick
    to narrow the drawing to a handful.
    """

    def setUp(self):
        super().setUp()
        self.rack = make_rack(self.site, name='R1', u_height=10)
        self.switch = make_device(
            self.site, self.rack, 'tor', self.switch_role, self.manufacturer, position=10, interfaces=2
        )
        self.server = make_device(self.site, self.rack, 'srv', self.role, self.manufacturer, position=1, interfaces=2)
        from netbox_spatial_lens.tests.base import cable

        cable(self.server.interfaces.first(), self.switch.interfaces.first())

    def _get(self):
        return self.client.get(reverse('dcim:rack_lens', args=[self.rack.pk]))

    def test_the_cabling_list_is_a_finder(self):
        response = self._get()
        self.assertContains(response, 'data-lens-finder="cables"')
        self.assertContains(response, 'data-lens-finder-search')

    def _searched_names(self) -> list[set[str]]:
        cable_id = self.server.interfaces.first().cable_id
        rows = re.findall(rf'data-lens-pick="{cable_id}"\s+data-lens-name="([^"]*)"', self._get().content.decode())
        self.assertTrue(rows)
        return [set(row.split()) for row in rows]

    def test_a_row_names_both_ends_so_it_can_be_searched_for(self):
        for words in self._searched_names():
            self.assertLessEqual({'srv', 'tor'}, words)

    def test_a_cable_inside_the_rack_is_not_found_by_a_missing_rack(self):
        for words in self._searched_names():
            self.assertNotIn('None', words)

    def test_the_card_says_where_the_cables_are(self):
        # An empty card reads as "no cabling", which is the one thing it must not say when
        # there are thirty-six of them behind a button.
        response = self._get()
        self.assertContains(response, 'data-lens-cabling="rack"')
        self.assertContains(response, 'Find a cable')

    def test_a_device_still_carries_its_own_cabling(self):
        # Selecting a device narrows the card to that device, which is a short list and stays.
        response = self._get()
        self.assertContains(response, f'data-lens-cabling="{self.switch.pk}"')

    def test_a_cable_between_two_ports_of_one_device_is_listed_once_under_it(self):
        rack = make_rack(self.site, name='Loop')
        device = make_device(self.site, rack, 'looped', self.role, self.manufacturer, interfaces=2)
        first, second = device.interfaces.all()
        cable(first, second)
        response = self.client.get(reverse('dcim:rack_lens', args=[rack.pk]))
        runs = {mounted.device.pk: listed for mounted, listed in response.context['runs_by_device']}
        self.assertEqual(len(runs[device.pk]), 1)

    def test_a_rack_with_no_cabling_offers_no_finder(self):
        bare = make_rack(self.site, name='R2', u_height=10)
        response = self.client.get(reverse('dcim:rack_lens', args=[bare.pk]))
        self.assertNotContains(response, 'data-lens-finder="cables"')


class SiteLensViewTest(ViewTestCase):
    """
    The level between the world and a floor.

    A site is one room often enough that the map used to go straight to a floor, which quietly
    told anyone with several rooms that they had one. The site names all of them.
    """

    def setUp(self):
        super().setUp()
        from dcim.models import Location

        self.row = Location.objects.create(site=self.site, name='Row 1', slug='row-1')
        self.hall = make_floor(self.site, name='Hall')
        self.row_floor = make_floor(self.site, name='Row 1 floor')
        self.row_floor.site, self.row_floor.location = None, self.row
        self.row_floor.save()

    def _url(self):
        return reverse('dcim:site_lens', args=[self.site.pk])

    def test_it_names_every_room_in_the_site(self):
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Hall')
        self.assertContains(response, 'Row 1 floor')

    def test_a_thumbnail_carries_no_data_for_a_script(self):
        # The site page runs no script, and on a site of 250 racks the data a script reads was a fifth of the page.
        place(self.hall, make_rack(self.site, name='R1'))
        # A floor with no racks shows its background instead.
        FloorLayer.objects.create(
            floor=self.row_floor, name='Plan', external_url='https://example.invalid/plan.png', width=2000, height=2000
        )
        self.assertContains(self.client.get(self.hall.get_absolute_url()), 'data-facts=')
        drawings = re.findall(r'<svg class="lens-floor".*?</svg>', self.client.get(self._url()).content.decode(), re.S)
        self.assertTrue(any('class="lens-rack' in drawing for drawing in drawings))
        self.assertTrue(any('<image ' in drawing for drawing in drawings))
        for drawing in drawings:
            self.assertNotIn(' data-', drawing)

    def test_a_room_in_another_site_is_not_listed(self):
        other = Site.objects.create(name='Elsewhere', slug='elsewhere')
        make_floor(other, name='Not mine')
        self.assertNotContains(self.client.get(self._url()), 'Not mine')

    def test_a_rack_on_no_floor_is_reported_rather_than_dropped(self):
        make_rack(self.site, name='Homeless')
        response = self.client.get(self._url())
        self.assertContains(response, 'Homeless')

    def test_a_room_the_reader_may_not_see_is_not_listed(self):
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor', constraints={'name': 'Hall'})
        grant(self.user, 'dcim.site')
        response = self.client.get(self._url())
        self.assertContains(response, 'Hall')
        self.assertNotContains(response, 'Row 1 floor')

    def test_the_cost_does_not_grow_with_the_rooms(self):
        # Each room drawn on its own repeated the placement, device count, space and power
        # queries, so a site of twenty rooms cost twenty times one. Every room here has a rack
        # with a feed, so the power walk has something to read in each of them.
        def cost(rooms):
            site = Site.objects.create(name=f'{rooms} rooms', slug=f'rooms-{rooms}')
            for n in range(rooms):
                rack = make_rack(site, name=f'R{rooms}-{n}')
                power_feed(rack, name=f'feed-{rooms}-{n}')
                place(make_floor(site, name=f'Room {n}'), rack)
            url = reverse('dcim:site_lens', args=[site.pk])
            self.client.get(url)
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        self.assertEqual(cost(4), cost(1))


def bind(floor, location):
    """Bind a floor to a location instead of to its site."""
    floor.site, floor.location = None, location
    floor.save()
    return floor


def set_level(location, level):
    """Give a location a floor level in the custom field `levels_on` names."""
    location.custom_field_data['floor_level'] = level
    location.save()


def levels_on():
    """The plugin's settings with the floor levels read from a location custom field `floor_level`."""
    lens = {**settings.PLUGINS_CONFIG['netbox_spatial_lens'], 'floor_level_field': 'floor_level'}
    return override_settings(PLUGINS_CONFIG={**settings.PLUGINS_CONFIG, 'netbox_spatial_lens': lens})


class BuildingIndexTest(ViewTestCase):
    """
    The floors of a site filed by building and storey, and a tab on each location.

    An estate filed site > building > storey > room had every one of its rooms in one flat grid,
    a hundred cards in name order, with nothing saying which building or storey a room is on.
    """

    def setUp(self):
        super().setUp()
        from dcim.models import Location

        self.enterContext(levels_on())
        self.building = Location.objects.create(site=self.site, name='Tower', slug='tower')
        self.ground = Location.objects.create(site=self.site, name='G', slug='g', parent=self.building)
        self.upper = Location.objects.create(site=self.site, name='1', slug='1', parent=self.building)
        set_level(self.ground, 0)
        set_level(self.upper, 1)
        self.site_plan = make_floor(self.site, name='Campus plan')
        self.ground_floor = bind(make_floor(self.site, name='Ground hall'), self.ground)
        self.upper_floor = bind(make_floor(self.site, name='Upper hall'), self.upper)

    def _site_url(self):
        return reverse('dcim:site_lens', args=[self.site.pk])

    def _location_url(self, location):
        return reverse('dcim:location_lens', args=[location.pk])

    def _building_heading(self, location):
        return (
            '<h2 class="lens-index__heading"><i class="mdi mdi-office-building-outline" aria-hidden="true"></i>'
            f'<a href="{self._location_url(location)}">{location.name}</a></h2>'
        )

    def _storey_heading(self, location):
        return (
            '<h3 class="lens-index__storey"><i class="mdi mdi-layers-outline" aria-hidden="true"></i>'
            f'<a href="{self._location_url(location)}">{location.name}</a></h3>'
        )

    def test_the_site_plans_come_first_and_the_storeys_from_the_top_down(self):
        content = self.client.get(self._site_url()).content.decode()
        self.assertLess(content.index('Campus plan'), content.index('Tower'))
        self.assertLess(content.index('Tower'), content.index('Upper hall'))
        self.assertLess(content.index('Upper hall'), content.index('Ground hall'))

    def test_a_site_whose_locations_have_no_level_keeps_its_grid(self):
        # A datacentre filed hall > cage: without a level, no hall is read as a building.
        for location in (self.ground, self.upper):
            set_level(location, None)
        response = self.client.get(self._site_url())
        self.assertContains(response, 'Upper hall')
        self.assertNotContains(response, 'lens-building')
        self.assertNotContains(response, 'lens-index__heading')

    def test_with_no_custom_field_named_the_levels_are_not_read(self):
        lens = {**settings.PLUGINS_CONFIG['netbox_spatial_lens'], 'floor_level_field': ''}
        with override_settings(PLUGINS_CONFIG={**settings.PLUGINS_CONFIG, 'netbox_spatial_lens': lens}):
            response = self.client.get(self._site_url())
        self.assertContains(response, 'Upper hall')
        self.assertNotContains(response, 'lens-building')

    def test_a_storey_holding_only_its_own_plan_has_a_heading(self):
        # Without one, its card joined the building's run and read as one more plan of the building.
        content = self.client.get(self._site_url()).content.decode()
        self.assertInHTML(self._storey_heading(self.ground), content)
        self.assertInHTML(self._storey_heading(self.upper), content)
        self.assertNotIn('lens-scope', content)

    def test_a_storey_with_more_than_its_own_plan_has_a_heading(self):
        bind(make_floor(self.site, name='Ground annex'), self.ground)
        self.assertInHTML(self._storey_heading(self.ground), self.client.get(self._site_url()).content.decode())

    def test_a_card_does_not_repeat_the_name_of_its_location(self):
        from dcim.models import Location

        room = Location.objects.create(site=self.site, name='MDC', slug='mdc', parent=self.upper)
        bind(make_floor(self.site, name='MDC'), room)
        bind(make_floor(self.site, name='Store'), room)
        response = self.client.get(self._site_url())
        self.assertContains(response, '<span class="lens-scope">MDC</span>', count=1, html=True)

    def test_a_root_location_with_a_level_is_a_storey_of_no_building(self):
        from dcim.models import Location

        hall = Location.objects.create(site=self.site, name='Hall', slug='hall')
        corner = Location.objects.create(site=self.site, name='Corner', slug='corner', parent=hall)
        set_level(hall, 0)
        bind(make_floor(self.site, name='Hall floor'), hall)
        bind(make_floor(self.site, name='Corner room'), corner)
        content = self.client.get(self._site_url()).content.decode()
        self.assertInHTML(self._storey_heading(hall), content)
        self.assertInHTML(self._building_heading(hall), content, count=0)

    def test_a_building_has_a_tab_with_its_own_floors(self):
        response = self.client.get(self._location_url(self.building))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Upper hall')
        self.assertContains(response, 'Ground hall')
        self.assertNotContains(response, 'Campus plan')

    def test_a_location_tab_heads_nothing_its_title_and_way_up_already_name(self):
        bind(make_floor(self.site, name='Ground annex'), self.ground)
        response = self.client.get(self._location_url(self.ground))
        self.assertContains(response, 'Ground annex')
        self.assertNotContains(response, 'lens-index__heading')
        self.assertNotContains(response, 'lens-index__storey')

    def test_the_location_tab_counts_no_floor_the_reader_may_not_view(self):
        # NetBox hands a tab's badge no request, so a badge could only count every floor.
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor', constraints={'pk': self.upper_floor.pk})
        grant(self.user, 'dcim.site')
        grant(self.user, 'dcim.location')
        content = self.client.get(reverse('dcim:location', args=[self.building.pk])).content.decode()
        self.assertRegex(content, r'Spatial Lens\s*</a>')

    def test_a_storey_tab_lists_only_its_own_floors(self):
        response = self.client.get(self._location_url(self.ground))
        self.assertContains(response, 'Ground hall')
        self.assertNotContains(response, 'Upper hall')

    def test_the_way_up_from_a_storey_names_its_building(self):
        response = self.client.get(self._location_url(self.ground))
        self.assertContains(response, f'href="{self._location_url(self.building)}"')

    def test_the_way_up_from_a_floor_names_its_building(self):
        response = self.client.get(self.upper_floor.get_absolute_url())
        self.assertContains(response, f'href="{self._location_url(self.building)}"')

    def test_the_way_up_from_a_building_plan_names_the_building(self):
        plan = bind(make_floor(self.site, name='Building plan'), self.building)
        response = self.client.get(plan.get_absolute_url())
        self.assertContains(response, f'href="{self._location_url(self.building)}"')

    def test_the_way_up_leaves_out_a_location_named_like_the_floor(self):
        # The floor is the next step, so the strip would say "G" twice in a row.
        plan = bind(make_floor(self.site, name='G'), self.ground)
        rack = make_rack(self.site, name='R-G', location=self.ground)
        place(plan, rack)
        for page in (plan.get_absolute_url(), reverse('dcim:rack_lens', args=[rack.pk])):
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertContains(response, f'href="{self._location_url(self.building)}"')
                self.assertNotContains(response, f'href="{self._location_url(self.ground)}"')

    def _draw_behind(self, *plans):
        from netbox_spatial_lens.models import FloorLayer

        for plan in plans:
            FloorLayer.objects.create(
                floor=plan, name=plan.name, external_url=f'https://example.com/{plan.pk}.png', width=1000, height=800
            )

    def test_only_a_floor_with_no_racks_draws_its_background(self):
        # Where it has no racks the drawing is what the card shows; each is a full-size image.
        section = bind(make_floor(self.site, name='Section'), self.building)
        place(self.ground_floor, make_rack(self.site, name='R-G', location=self.ground))
        self._draw_behind(self.site_plan, section, self.upper_floor, self.ground_floor)
        response = self.client.get(self._site_url())
        for plan in (self.site_plan, section, self.upper_floor):
            self.assertContains(response, f'https://example.com/{plan.pk}.png')
        self.assertNotContains(response, f'https://example.com/{self.ground_floor.pk}.png')

    def test_on_a_site_with_no_level_a_hall_with_racks_draws_no_background(self):
        # The rule reads no location, so a flat datacentre's racked halls load no image, as on master.
        for location in (self.ground, self.upper):
            set_level(location, None)
        place(self.site_plan, make_rack(self.site, name='R-1'))
        self._draw_behind(self.site_plan, self.upper_floor)
        response = self.client.get(self._site_url())
        self.assertNotContains(response, f'https://example.com/{self.site_plan.pk}.png')
        self.assertContains(response, f'https://example.com/{self.upper_floor.pk}.png')

    def test_the_way_up_names_no_location_the_reader_may_not_view(self):
        rack = make_rack(self.site, name='R-1', location=self.upper)
        place(self.upper_floor, rack)
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor', ('view', 'change'))
        for model in ('netbox_spatial_lens.rackplacement', 'dcim.site', 'dcim.rack', 'dcim.device'):
            grant(self.user, model)
        grant(self.user, 'dcim.location', constraints={'name__in': ['G', '1']})
        pages = (
            self.upper_floor.get_absolute_url(),
            reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.upper_floor.pk]),
            reverse('dcim:rack_lens', args=[rack.pk]),
            self._location_url(self.upper),
        )
        for page in pages:
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertContains(response, f'href="{reverse("dcim:site_lens", args=[self.site.pk])}"')
                self.assertNotContains(response, f'href="{self._location_url(self.building)}"')

    def test_a_background_the_reader_may_not_view_is_not_on_the_thumbnail(self):
        from netbox_spatial_lens.models import FloorLayer

        FloorLayer.objects.create(
            floor=self.site_plan,
            name='Secret plan',
            external_url='https://example.com/secret.png',
            width=1000,
            height=800,
        )
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor')
        grant(self.user, 'dcim.site')
        response = self.client.get(self._site_url())
        self.assertContains(response, 'Campus plan')
        self.assertNotContains(response, 'secret.png')

    def test_a_rack_on_no_floor_in_the_building_is_reported(self):
        make_rack(self.site, name='Homeless', location=self.upper)
        self.assertContains(self.client.get(self._location_url(self.building)), 'Homeless')

    def test_a_building_the_reader_may_not_see_is_not_named(self):
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor')
        grant(self.user, 'dcim.site')
        grant(self.user, 'dcim.location', constraints={'name__in': ['G', '1']})
        response = self.client.get(self._site_url())
        self.assertContains(response, 'Upper hall')
        self.assertNotContains(response, 'Tower')

    def test_a_floor_bound_to_a_building_the_reader_may_not_see_does_not_name_it(self):
        plan = bind(make_floor(self.site, name='Building plan'), self.building)
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor', constraints={'pk': plan.pk})
        grant(self.user, 'dcim.site')
        grant(self.user, 'dcim.location', constraints={'name__in': ['G', '1']})
        response = self.client.get(self._site_url())
        self.assertContains(response, 'Building plan')
        self.assertNotContains(response, 'Tower')

    def test_the_cost_does_not_grow_with_the_buildings(self):
        from dcim.models import Location

        def cost(buildings):
            site = Site.objects.create(name=f'{buildings} buildings', slug=f'buildings-{buildings}')
            for n in range(buildings):
                building = Location.objects.create(site=site, name=f'B{n}', slug=f'b{n}-{buildings}')
                storey = Location.objects.create(site=site, name='G', slug=f'g{n}-{buildings}', parent=building)
                set_level(storey, 0)
                rack = make_rack(site, name=f'R{buildings}-{n}', location=storey)
                place(bind(make_floor(site, name=f'Hall {n}'), storey), rack)
            url = reverse('dcim:site_lens', args=[site.pk])
            self.client.get(url)
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        self.assertEqual(cost(3), cost(1))


class SiteColouringFallbackTest(ViewTestCase):
    """
    The site page opens on a colouring with data, as a floor does.

    It opened on the racks' default, Power, whatever the racks had, so on a site with no feeds every
    thumbnail was grey, and a click on one opened a floor in Space: the colours changed on the way in.
    """

    @classmethod
    def setUpTestData(cls):
        from dcim.models import Location

        super().setUpTestData()
        cls.tower = Location.objects.create(site=cls.site, name='Tower', slug='tower')
        storey = Location.objects.create(site=cls.site, name='G', slug='g', parent=cls.tower)
        room = Location.objects.create(site=cls.site, name='Room', slug='room', parent=storey)
        # A quarter full and fed by nothing on either floor: Space has a reading, Power has none.
        cls.hall = make_floor(cls.site, name='Hall', width=20, depth=10)
        cls.hall.site, cls.hall.location = None, storey
        cls.hall.save()
        hall_rack = make_rack(cls.site, name='H1', u_height=40, location=room)
        make_device(cls.site, hall_rack, 'hall-server', cls.role, cls.manufacturer, position=1, u_height=10)
        place(cls.hall, hall_rack, x=500, y=500)
        cls.yard = make_floor(cls.site, name='Yard', width=20, depth=10)
        cls.yard_rack = make_rack(cls.site, name='Y1', u_height=40)
        make_device(cls.site, cls.yard_rack, 'yard-server', cls.role, cls.manufacturer, position=1, u_height=10)
        place(cls.yard, cls.yard_rack, x=500, y=500)
        cls.site_page = reverse('dcim:site_lens', args=[cls.site.pk])
        cls.tower_page = reverse('dcim:location_lens', args=[cls.tower.pk])

    def drawn(self, url, name):
        """What a reader sees of the rack named `name` on the page at `url`: the reading in its title, and its fill."""
        html = self.client.get(url).content.decode()
        ((title, body),) = re.findall(
            rf'<title>({name}(?: &#183; [^<]*)?)</title>\s*<rect class="lens-rack-body"([^>]*)>', html
        )
        fill = re.search(r'style="fill: ([^;]*);"', body)
        return {'value': title.split(' &#183; ')[1] if ' &#183; ' in title else '', 'colour': fill[1] if fill else ''}

    def test_a_site_with_no_power_opens_on_the_first_colouring_with_data(self):
        response = self.client.get(self.site_page)
        self.assertEqual(response.context['colouring'].name, 'space')
        self.assertContains(response, 'Power has no data on this site.')
        # The thumbnails wear what their floors open with, so a click keeps the colours.
        for floor, rack in ((self.hall, 'H1'), (self.yard, 'Y1')):
            thumbnail = self.drawn(self.site_page, rack)
            self.assertIn('used', thumbnail['value'])
            self.assertEqual(thumbnail, self.drawn(floor.get_absolute_url(), rack))

    def test_a_colouring_named_in_the_link_is_kept(self):
        response = self.client.get(f'{self.site_page}?colour=power')
        self.assertEqual(response.context['colouring'].name, 'power')
        self.assertNotContains(response, 'has no data')
        self.assertEqual(self.drawn(f'{self.site_page}?colour=power', 'H1')['value'], NO_READING.label)

    def test_one_rack_with_power_keeps_the_whole_page_on_power(self):
        power_feed(self.yard_rack)
        response = self.client.get(self.site_page)
        self.assertEqual(response.context['colouring'].name, 'power')
        self.assertNotContains(response, 'has no data')
        # The page falls back as a whole or not at all, so the hall stays grey under Power.
        self.assertEqual(self.drawn(self.site_page, 'H1')['value'], NO_READING.label)

    def test_a_location_tab_falls_back_as_the_site_page_does(self):
        response = self.client.get(self.tower_page)
        self.assertEqual(response.context['colouring'].name, 'space')
        self.assertContains(response, 'Power has no data in this location.')
        self.assertIn('used', self.drawn(self.tower_page, 'H1')['value'])

    def test_falling_back_costs_the_same_for_one_floor_as_for_several(self):
        def cost(floors):
            site = Site.objects.create(name=f'{floors} unfed', slug=f'unfed-{floors}')
            for n in range(floors):
                rack = make_rack(site, name=f'U{floors}-{n}', u_height=40)
                make_device(site, rack, f'unfed-{floors}-{n}', self.role, self.manufacturer, u_height=10)
                place(make_floor(site, name=f'Room {n}'), rack)
            url = reverse('dcim:site_lens', args=[site.pk])
            self.assertEqual(self.client.get(url).context['colouring'].name, 'space')
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        self.assertEqual(cost(4), cost(1))


class SiteLinkTest(ViewTestCase):
    """
    Where a marker on the world map takes you.

    It used to be `dict(site_id, floor_pk)`, so a site with two rooms lost one of them to the
    dictionary, and a room bound to a location was not in the mapping at all.
    """

    def setUp(self):
        super().setUp()
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.save()

    def _url_for_site(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        node = next(n for n in response.context['world'].nodes if n.object_id == self.site.pk)
        return node.url

    def test_one_room_goes_straight_to_it(self):
        floor = make_floor(self.site, name='Hall')
        self.assertEqual(self._url_for_site(), floor.get_absolute_url())

    def test_a_room_bound_to_a_location_is_still_reached(self):
        from dcim.models import Location

        row = Location.objects.create(site=self.site, name='Row 1', slug='row-1')
        floor = make_floor(self.site, name='Row 1 floor')
        floor.site, floor.location = None, row
        floor.save()
        self.assertEqual(self._url_for_site(), floor.get_absolute_url())

    def test_several_rooms_go_to_the_site_rather_than_to_one_of_them(self):
        make_floor(self.site, name='Hall')
        make_floor(self.site, name='Annexe')
        self.assertEqual(self._url_for_site(), reverse('dcim:site_lens', args=[self.site.pk]))

    def test_no_room_at_all_goes_to_the_site_lens_tab(self):
        # The Spatial Lens tab lists the site's racks and offers to add a floor; NetBox's own site page
        # is one tab away from it.
        self.assertEqual(self._url_for_site(), reverse('dcim:site_lens', args=[self.site.pk]))


class WorldViewTest(ViewTestCase):
    def test_it_renders_with_no_geocoded_sites(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No site has coordinates recorded')

    def test_a_geocoded_site_appears(self):
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.save()
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        self.assertContains(response, self.site.name)
        self.assertContains(response, 'data-lens-title="World map"')

    def test_the_map_offers_every_colouring(self):
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.save()
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        for colouring in registry.all(Level.SITES):
            self.assertContains(response, f'?sites={colouring.name}')

    def test_the_finders_carry_every_site_and_a_way_to_filter_them(self):
        # The lists are behind a button now, so the page must still hold every row: the filter
        # and the ticks work on what is already there rather than asking the server again.
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.save()
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        self.assertContains(response, 'data-lens-finder="sites"')
        self.assertContains(response, 'data-lens-finder="circuits"')
        self.assertContains(response, 'data-lens-finder-search')
        self.assertContains(response, f'data-lens-name="{self.site.name}"')

    def test_a_colouring_named_in_the_url_is_the_one_drawn(self):
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.status = 'planned'
        self.site.save()
        response = self.client.get(f'{reverse("plugins:netbox_spatial_lens:world")}?sites=status')
        self.assertEqual(response.context['colouring'].name, 'status')
        self.assertContains(response, self.site.get_status_display())

    def test_an_unknown_colouring_falls_back_rather_than_failing(self):
        # A link carrying a colouring a later release removed should still open the map.
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.save()
        response = self.client.get(f'{reverse("plugins:netbox_spatial_lens:world")}?sites=no-such-thing')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['colouring'].name, 'group')

    def test_with_the_default_colouring_switched_off_the_map_uses_the_first_left(self):
        # `builtin_site_colourings: ['status']` with the default left at 'group': the map used to
        # be drawn by nothing while Status sat on the toolbar.
        self.site.latitude, self.site.longitude = 51.5, -0.12
        self.site.status = 'planned'
        self.site.save()
        config = copy.deepcopy(settings.PLUGINS_CONFIG)
        config['netbox_spatial_lens']['builtin_site_colourings'] = ['status']
        self.addCleanup(registry.reload)
        with override_settings(PLUGINS_CONFIG=config):
            registry.reload()
            response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
            node = next(n for n in build_world().nodes if n.object_id == self.site.pk)
        self.assertEqual(response.context['colouring'].name, 'status')
        self.assertEqual(node.band, self.site.get_status_display())


class FullPageLoadTest(ViewTestCase):
    """
    The pages that start a drawing from a module script ask Turbo Drive for a full page load.
    """

    def test_every_page_with_a_drawing_asks_for_a_full_load(self):
        floor = make_floor(self.site)
        rack = make_rack(self.site)
        place(floor, rack)
        urls = {
            'floor': floor.get_absolute_url(),
            'layout editor': reverse('plugins:netbox_spatial_lens:floor_layout', args=[floor.pk]),
            'rack': reverse('dcim:rack_lens', args=[rack.pk]),
            'site': reverse('dcim:site_lens', args=[self.site.pk]),
            'world map': reverse('plugins:netbox_spatial_lens:world'),
            'layer upload': reverse('plugins:netbox_spatial_lens:floorlayer_add'),
        }
        for page, url in urls.items():
            with self.subTest(page=page):
                html = self.client.get(url).content.decode()
                self.assertIn('<meta name="turbo-visit-control" content="reload">', html[: html.index('</head>')])


class TraceViewTest(ViewTestCase):
    def test_an_unknown_termination_is_a_404_not_a_500(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:trace', args=['dcim.interface', 10_000_000]))
        self.assertEqual(response.status_code, 404)

    def test_a_real_termination_returns_hops(self):
        rack = make_rack(self.site, u_height=10)
        device = make_device(self.site, rack, 'srv', self.role, self.manufacturer, interfaces=1)
        response = self.client.get(
            reverse(
                'plugins:netbox_spatial_lens:trace',
                args=['dcim.interface', device.interfaces.first().pk],
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('hops', response.json())

    def test_it_refuses_a_user_who_cannot_read_cables(self):
        plain = User.objects.create_user('plain', password='x')
        self.client.force_login(plain)
        response = self.client.get(reverse('plugins:netbox_spatial_lens:trace', args=['dcim.interface', 1]))
        self.assertEqual(response.status_code, 403)


class BulkActionTest(ViewTestCase):
    """
    Every bulk action the list offers must actually be routed.

    NetBox's list template renders the bulk edit and delete buttons whether or not the plugin
    routes them, and an unrouted one comes out as formaction="None". Clicking it posts to
    /floors/None and answers "the requested page does not exist", which looks like a broken
    delete rather than a missing view.
    """

    def setUp(self):
        super().setUp()
        self.floor = make_floor(self.site)
        self.rack = make_rack(self.site)
        self.placement = place(self.floor, self.rack)

    def test_no_list_offers_an_unrouted_action(self):
        for url in (
            reverse('plugins:netbox_spatial_lens:floor_list'),
            reverse('plugins:netbox_spatial_lens:rackplacement_list'),
        ):
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), 'formaction="None"')

    def test_no_list_offers_an_unrouted_button(self):
        for name in ('floor_list', 'rackplacement_list', 'floorlayer_list'):
            with self.subTest(name=name):
                self.assertNotContains(self.client.get(reverse(f'plugins:netbox_spatial_lens:{name}')), 'href="None"')

    def _import(self, name: str, csv: str):
        return self.client.post(
            reverse(f'plugins:netbox_spatial_lens:{name}_bulk_import'),
            {'data': csv, 'format': 'csv', 'csv_delimiter': 'auto'},
        )

    def test_floors_are_imported_bound_to_a_site_or_to_one_of_its_locations(self):
        from dcim.models import Location

        location = Location.objects.create(site=self.site, name='Row 9', slug='row-9')
        response = self._import(
            'floor',
            f'site,location,name,width,depth\n{self.site.name},,Hall A,12.5,8\n{self.site.name},Row 9,Hall B,6,4\n',
        )
        self.assertEqual(response.status_code, 302, response.content[:3000])
        hall_a, hall_b = Floor.objects.get(name='Hall A'), Floor.objects.get(name='Hall B')
        self.assertEqual((hall_a.site, hall_a.location, hall_a.unit), (self.site, None, 'm'))
        self.assertEqual((hall_b.site, hall_b.location), (None, location))

    def test_placements_are_imported_by_the_names_of_the_site_the_floor_and_the_rack(self):
        from netbox_spatial_lens.models import RackPlacement

        other = Site.objects.create(name='Elsewhere', slug='elsewhere')
        make_rack(other, name='R7')
        rack = make_rack(self.site, name='R7')
        response = self._import(
            'rackplacement', f'site,floor,rack,x,y,rotation\n{self.site.name},{self.floor.name},R7,250,300,180\n'
        )
        self.assertEqual(response.status_code, 302, response.content[:3000])
        placement = RackPlacement.objects.get(rack=rack)
        self.assertEqual((placement.floor, float(placement.x), float(placement.rotation)), (self.floor, 250, 180))

    def test_an_import_may_name_the_site_by_its_slug(self):
        from netbox_spatial_lens.models import RackPlacement

        rack = make_rack(self.site, name='R9')
        response = self._import(
            'rackplacement', f'site.slug,floor,rack,x,y\n{self.site.slug},{self.floor.name},R9,250,300\n'
        )
        self.assertEqual(response.status_code, 302, response.content[:3000])
        self.assertEqual(float(RackPlacement.objects.get(rack=rack, floor=self.floor).rotation), 0)

    def test_a_placement_outside_the_room_is_refused_on_import(self):
        make_rack(self.site, name='R8')
        response = self._import(
            'rackplacement', f'site,floor,rack,x,y\n{self.site.name},{self.floor.name},R8,99999,300\n'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Must be between 0 and')

    def test_bulk_delete_removes_the_floors(self):
        response = self.client.post(
            reverse('plugins:netbox_spatial_lens:floor_bulk_delete'),
            {'pk': [self.floor.pk], 'confirm': True, '_confirm': True},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Floor.objects.filter(pk=self.floor.pk).exists())

    def test_deleting_a_floor_lands_somewhere_that_exists(self):
        # The symptom that started this: the redirect after a delete must not be a 404.
        response = self.client.post(
            reverse('plugins:netbox_spatial_lens:floor_delete', args=[self.floor.pk]),
            {'confirm': True},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'does not exist')


class WorldColouringTest(LensTestCase):
    """
    Sites coloured by group, status, tenant or region.

    The legend on this map is also its filter, so whatever the map cannot colour by is a
    question nobody can ask of it. The rules the tests guard: every point on the map is
    accounted for by the legend, and no colour is explained twice.
    """

    def test_the_map_colours_by_group_when_no_colouring_is_named(self):
        from dcim.models import SiteGroup

        group = SiteGroup.objects.create(name='Branch Offices', slug='branch')
        site = Site.objects.create(name='Branch 1', slug='branch-1', group=group, latitude=51.5, longitude=-0.1)
        node = next(n for n in build_world().nodes if n.object_id == site.pk)
        self.assertEqual(node.band, 'Branch Offices')
        self.assertEqual(node.colour, categorical_colour('Branch Offices'))

    def test_the_hover_card_names_what_the_colouring_says(self):
        site = Site.objects.create(name='Owned', slug='owned', latitude=51.5, longitude=-0.1)

        def owner(sites, context):
            return {s.pk: Reading('Paid by Acme', facts=[('Contract', 'C-42')]) for s in sites}

        world = build_world(colouring=Colouring(Level.SITES, 'owner', 'Owner', owner))
        node = next(n for n in world.nodes if n.object_id == site.pk)
        self.assertEqual(node.facts[0], ('Owner', 'Paid by Acme'))
        # A reading may add lines of its own to the card.
        self.assertIn(('Contract', 'C-42'), node.facts)

    def test_coloured_by_status_the_status_is_not_named_twice(self):
        # The status is the card's badge already.
        site = Site.objects.create(name='Live', slug='live', latitude=51.5, longitude=-0.1)
        world = build_world(colouring=registry.get(Level.SITES, 'status'))
        node = next(n for n in world.nodes if n.object_id == site.pk)
        self.assertNotIn(('Status', site.get_status_display()), node.facts)

    def test_coloured_by_group_the_group_is_not_named_twice(self):
        from dcim.models import SiteGroup

        group = SiteGroup.objects.create(name='Europe', slug='europe')
        site = Site.objects.create(name='Grouped', slug='grouped', group=group, latitude=51.5, longitude=-0.1)
        world = build_world(colouring=registry.get(Level.SITES, 'group'))
        node = next(n for n in world.nodes if n.object_id == site.pk)
        self.assertEqual([fact for fact in node.facts if fact[1] == 'Europe'], [('Group', 'Europe')])

    def test_the_map_colours_by_the_colouring_it_is_given(self):
        site = Site.objects.create(name='Planned', slug='planned', status='planned', latitude=51.5, longitude=-0.1)
        world = build_world(colouring=registry.get(Level.SITES, 'status'))
        node = next(n for n in world.nodes if n.object_id == site.pk)
        self.assertEqual(node.band, site.get_status_display())

    def test_a_site_the_colouring_cannot_answer_for_is_grey_and_counted(self):
        Site.objects.create(name='Loose', slug='loose', latitude=51.5, longitude=-0.1)
        world = build_world(colouring=registry.get(Level.SITES, 'tenant'))
        entry = next(e for e in world.legend if e.label == 'No data')
        self.assertEqual(entry.count, 1)
        self.assertEqual(entry.colour, NO_DATA)

    def test_the_whole_legend_is_free_of_repeated_colours(self):
        # A band is picked by its colour, so two bands sharing one are selected together: the
        # reader clicks New York and gets the provider networks as well. The permanent bands,
        # the no-data grey and the provider purple, are as much a part of that as the named
        # ones, which is why this is asserted over the finished legend rather than the
        # colouring's own output.
        from dcim.models import Region

        for index in range(12):
            region = Region.objects.create(name=f'R{index}', slug=f'r{index}')
            Site.objects.create(
                name=f'S{index}',
                slug=f's{index}',
                region=region,
                latitude=40 + index,
                longitude=index,
            )
        legend = build_world(colouring=registry.get(Level.SITES, 'region')).legend
        colours = [e.colour for e in legend]
        self.assertEqual(len(set(colours)), len(colours))

    def test_the_legend_accounts_for_every_site_under_every_colouring(self):
        from dcim.models import SiteGroup

        group = SiteGroup.objects.create(name='Europe', slug='europe')
        Site.objects.create(name='A', slug='a', group=group, latitude=51.5, longitude=-0.1)
        Site.objects.create(name='B', slug='b', latitude=48.9, longitude=2.3)
        for colouring in registry.all(Level.SITES):
            world = build_world(colouring=colouring)
            self.assertEqual(
                sum(e.count for e in world.legend),
                len(world.site_nodes),
                f'the {colouring.name} legend loses a site',
            )


class WorldCircuitTest(LensTestCase):
    """
    Circuits coloured by their provider, and the legend that narrows to one.

    The map could colour its sites four ways and its circuits not at all, so "which of these
    is Level 3" was a question the drawing held the answer to and could not be asked.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other = Site.objects.create(name='Far', slug='far', latitude=48.9, longitude=2.3)
        cls.site.latitude, cls.site.longitude = 51.5, -0.1
        cls.site.save()

    def circuit(self, cid, provider_name):
        from circuits.models import Circuit, CircuitTermination, CircuitType, Provider

        kind, _ = CircuitType.objects.get_or_create(name='Transit', slug='transit')
        provider = None
        if provider_name:
            provider, _ = Provider.objects.get_or_create(
                name=provider_name, slug=provider_name.lower().replace(' ', '-')
            )
        circuit = Circuit.objects.create(cid=cid, provider=provider, type=kind, status='active')
        CircuitTermination.objects.create(circuit=circuit, term_side='A', termination=self.site)
        CircuitTermination.objects.create(circuit=circuit, term_side='Z', termination=self.other)
        return circuit

    def test_a_circuit_takes_its_provider_colour(self):
        self.circuit('CID-1', 'Level 3')
        link = build_world().links[0]
        self.assertEqual(link.colour, distinct_colours(['Level 3'])['Level 3'])

    def test_a_circuit_coloured_by_status_falls_in_the_band_of_its_status(self):
        live = self.circuit('CID-1', 'Level 3')
        planned = self.circuit('CID-2', 'Level 3')
        planned.status = 'planned'
        planned.save()
        world = build_world(circuit_colouring=registry.get(Level.CIRCUITS, 'status'))
        bands = {link.circuit.cid: link.band for link in world.links}
        self.assertEqual(bands, {'CID-1': live.get_status_display(), 'CID-2': 'Planned'})
        self.assertEqual({e.label: e.count for e in world.circuit_legend if e.count}, {'Active': 1, 'Planned': 1})

    def test_a_circuit_coloured_by_type_wears_the_colour_of_its_type(self):
        circuit = self.circuit('CID-1', 'Level 3')
        circuit.type.color = 'ff0000'
        circuit.type.save()
        link = build_world(circuit_colouring=registry.get(Level.CIRCUITS, 'type')).links[0]
        self.assertEqual(link.colour, '#ff0000')
        # The hover card names the reading, which the label does not already say.
        self.assertEqual(link.label, 'CID-1 · Level 3 · Transit')

    def test_the_card_of_a_circuit_lists_what_is_recorded_and_does_not_repeat_the_reading(self):
        circuit = self.circuit('CID-1', 'Level 3')
        circuit.commit_rate = 10_000_000
        circuit.save()
        by_provider = build_world().links[0]
        self.assertEqual(by_provider.facts, [('Provider', 'Level 3'), ('Type', 'Transit'), ('Commit rate', '10 Gbps')])
        # The status is the badge of the card, so the status colouring adds no line for it.
        by_status = build_world(circuit_colouring=registry.get(Level.CIRCUITS, 'status')).links[0]
        self.assertEqual(by_status.facts, by_provider.facts)

    def test_the_page_gives_the_map_the_way_into_each_circuit(self):
        circuit = self.circuit('CID-1', 'Level 3')
        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)
        config = self.client.get(reverse('plugins:netbox_spatial_lens:world')).context['map_config']
        link = config['links'][0]
        self.assertEqual((link['cid'], link['url'], link['status']), ('CID-1', circuit.get_absolute_url(), 'Active'))

    def test_a_circuit_with_no_tenant_is_no_data_by_tenant(self):
        self.circuit('CID-1', 'Level 3')
        world = build_world(circuit_colouring=registry.get(Level.CIRCUITS, 'tenant'))
        self.assertEqual(world.links[0].colour, NO_DATA)
        self.assertEqual(world.links[0].band, 'lens:no-data')

    def test_the_page_offers_every_circuit_colouring_and_keeps_the_site_one(self):
        self.circuit('CID-1', 'Level 3')
        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)
        url = reverse('plugins:netbox_spatial_lens:world')
        response = self.client.get(url, {'sites': 'status', 'circuits': 'type'})
        self.assertContains(response, 'Circuits by type')
        for name in ('provider', 'type', 'status', 'tenant'):
            self.assertContains(response, f'?sites=status&amp;circuits={name}')
        self.assertContains(response, '?sites=group&amp;circuits=type')

    def test_two_providers_are_two_bands(self):
        self.circuit('CID-1', 'Level 3')
        self.circuit('CID-2', 'CenturyLink')
        world = build_world()
        named = [e for e in world.circuit_legend if e.count]
        self.assertEqual(len(named), 2)
        self.assertEqual(len({e.colour for e in named}), 2)

    def test_the_grey_band_is_kept_at_zero_when_every_circuit_has_a_provider(self):
        # Kept, not dropped, so a circuit with no provider shows here and not in another network's colour.
        self.circuit('CID-1', 'Level 3')
        world = build_world()
        grey = next(e for e in world.circuit_legend if e.label == 'No data')
        self.assertEqual(grey.count, 0)
        self.assertEqual(grey.colour, NO_DATA)

    def test_the_legend_accounts_for_every_circuit_drawn(self):
        self.circuit('CID-1', 'Level 3')
        self.circuit('CID-2', 'Level 3')
        self.circuit('CID-3', 'CenturyLink')
        world = build_world()
        self.assertEqual(sum(e.count for e in world.circuit_legend), len(world.links))

    def test_the_legend_swatch_matches_the_line_it_explains(self):
        # The colours were chosen twice, once over every circuit and once over the drawn ones,
        # and the two sets need not agree: a provider whose only circuit is dropped changes the
        # answer for everybody after it. The legend then names a colour nothing on the map
        # wears, and picking that band hides every line and shows none.
        drawn = self.circuit('CID-1', 'Level 3')
        self.circuit('CID-2', 'CenturyLink')
        # A third circuit that cannot be drawn: one end is a site with no coordinates.
        from circuits.models import Circuit, CircuitTermination, CircuitType, Provider

        nowhere = Site.objects.create(name='Nowhere', slug='nowhere')
        kind = CircuitType.objects.get(slug='transit')
        provider, _ = Provider.objects.get_or_create(name='Undrawn', slug='undrawn')
        undrawn = Circuit.objects.create(cid='CID-3', provider=provider, type=kind, status='active')
        CircuitTermination.objects.create(circuit=undrawn, term_side='A', termination=self.site)
        CircuitTermination.objects.create(circuit=undrawn, term_side='Z', termination=nowhere)

        world = build_world()
        drawn_colours = {link.circuit.provider.name: link.colour for link in world.links}
        for entry in world.circuit_legend:
            if entry.label in drawn_colours:
                self.assertEqual(entry.colour, drawn_colours[entry.label], f'{entry.label} swatch')
        self.assertIn(drawn.provider.name, drawn_colours)

    def test_a_user_who_may_not_see_circuits_gets_none_of_them(self):
        # The map already restricts its sites. It read every circuit in the database, so a
        # user with no circuit permission still saw the CIDs, the providers and the commit
        # rates between the sites they were allowed to see.
        from circuits.models import Circuit

        self.circuit('CID-1', 'Level 3')
        self.assertEqual(len(build_world().links), 1)

        none = Circuit.objects.none()
        self.assertEqual(build_world(circuits=none).links, [])
        self.assertEqual(build_world(circuits=none).circuit_legend, [])

    def test_a_provider_network_the_reader_may_not_see_is_not_on_the_map(self):
        from circuits.models import CircuitTermination, ProviderNetwork

        circuit = self.circuit('CID-1', 'Level 3')
        network = ProviderNetwork.objects.create(name='MPLS cloud', provider=circuit.provider)
        z_end = CircuitTermination.objects.get(circuit=circuit, term_side='Z')
        z_end.termination = network
        z_end.save()
        self.assertEqual([n.label for n in build_world().nodes if n.kind == 'provider'], ['MPLS cloud'])

        world = build_world(provider_networks=ProviderNetwork.objects.none())
        self.assertEqual([n for n in world.nodes if n.kind == 'provider'], [])
        self.assertEqual(world.links, [])

    def test_an_estate_with_no_circuits_has_no_provider_legend(self):
        self.assertEqual(build_world().circuit_legend, [])


class WorldStatsTest(TestCase):
    """
    The strip above the map: what the estate is, before you read where it is.

    Built on a bare TestCase rather than the shared fixture, because these figures count every
    site the caller can see and a fixture site would sit in the totals unmentioned.
    """

    def test_an_empty_map_has_no_strip(self):
        self.assertEqual(build_world().stats, [])

    def test_the_strip_counts_the_whole_estate(self):
        Site.objects.create(name='A', slug='a', latitude=51.5, longitude=-0.1)
        Site.objects.create(name='B', slug='b', latitude=48.9, longitude=2.3)
        sites = next(s for s in build_world().stats if s.label == 'Sites')
        self.assertEqual(sites.value, '2')

    def test_the_sites_figure_does_not_argue_with_its_own_caption(self):
        # "Sites 1, 1 without coordinates" reads as an estate of one. The count has to be the
        # number the caption is subtracting from.
        Site.objects.create(name='A', slug='a', latitude=51.5, longitude=-0.1)
        Site.objects.create(name='Nowhere', slug='nowhere')
        sites = next(s for s in build_world().stats if s.label == 'Sites')
        self.assertEqual(sites.value, '2')
        self.assertIn('1 without coordinates', sites.detail)

    def test_the_strip_totals_the_racks_and_devices(self):
        site = Site.objects.create(name='A', slug='a', latitude=51.5, longitude=-0.1)
        make_rack(site, name='R1')
        make_rack(site, name='R2')
        stats = {s.label: s.value for s in build_world().stats}
        self.assertEqual(stats['Racks'], '2')


class PermissionTest(TestCase):
    """
    The plugin draws what the reader may see, and nothing else.

    A drawing is a query result with a picture around it. NetBox restricts the querysets its
    own views are built on, but a floor plan reads racks, a rack reads devices, and a map reads
    circuits, none of which is the view's own queryset. Left alone they are read with the
    plugin's permissions rather than the reader's, and the picture becomes a way to see objects
    the rest of NetBox refuses to show.
    """

    def setUp(self):
        self.site = Site.objects.create(name='Site', slug='site')
        self.other = Site.objects.create(name='Other', slug='other')
        self.floor = make_floor(self.site, width=20, depth=20)
        self.mine = make_rack(self.site, name='MINE')
        self.hidden = make_rack(self.site, name='HIDDEN')
        place(self.floor, self.mine, x=100, y=100)
        place(self.floor, self.hidden, x=400, y=100)

        self.user = create_test_user()
        self.client.force_login(self.user)

        # Everything the plugin's own pages need, and racks limited to one of the two.
        grant(self.user, 'netbox_spatial_lens.floor')
        grant(self.user, 'netbox_spatial_lens.rackplacement')
        grant(self.user, 'dcim.rack', constraints={'name': 'MINE'})
        grant(self.user, 'dcim.site')

    def test_a_floor_draws_only_the_racks_the_reader_may_see(self):
        response = self.client.get(self.floor.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'MINE')
        self.assertNotContains(response, 'HIDDEN')

    def test_the_floor_counts_only_the_racks_the_reader_may_see(self):
        # The stat strip and the legend are read as a tally of the room. Counting a cabinet the
        # reader cannot see makes the tally disagree with the plan beside it.
        response = self.client.get(self.floor.get_absolute_url())
        racks = next(s for s in response.context['stats'] if s.label == 'Racks')
        self.assertEqual(racks.value, '1')

    def test_the_map_counts_only_the_racks_the_reader_may_see(self):
        Site.objects.filter(pk=self.site.pk).update(latitude=51.5, longitude=-0.1)
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        racks = next(s for s in response.context['world'].stats if s.label == 'Racks')
        self.assertEqual(racks.value, '1')
