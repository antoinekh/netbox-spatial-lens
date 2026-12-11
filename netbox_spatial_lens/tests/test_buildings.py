"""
A site as buildings and storeys, read from the floor levels of its locations.

NetBox has no type on a location and no number on a storey, so a storey is a location with a
floor level, and its building is the root location above it. Tested on stand-in objects, because
none of it touches the database.
"""

from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from netbox_spatial_lens.buildings import file_cards, location_levels


def location(pk, name, parent=None, **custom_fields):
    return SimpleNamespace(
        pk=pk, name=name, parent_id=parent.pk if parent else None, custom_field_data=dict(custom_fields)
    )


def card(pk, name, site=None, location=None):
    """A stand-in for a floor's card: the filing reads only the floor's location."""
    floor = SimpleNamespace(pk=pk, name=name, site_id=site, location_id=location.pk if location else None)
    return SimpleNamespace(floor=floor)


def names(cards):
    return [card.floor.name for card in cards]


class LocationLevelsTest(SimpleTestCase):
    def test_a_level_is_read_from_the_custom_field_the_setting_names(self):
        ground = location(1, 'G', floor_level=0.0)
        mezzanine = location(2, 'M', floor_level=0.5)
        self.assertEqual(location_levels([ground, mezzanine], 'floor_level'), {1: Decimal(0), 2: Decimal('0.5')})

    def test_a_location_with_no_level_or_no_number_has_none(self):
        found = [
            location(1, 'G'),
            location(2, 'M', floor_level=None),
            location(3, 'X', floor_level='upstairs'),
            location(4, 'Y', floor_level=True),
        ]
        self.assertEqual(location_levels(found, 'floor_level'), {})

    def test_an_integer_field_gives_levels_too(self):
        self.assertEqual(location_levels([location(1, 'B1', floor_level=-1)], 'floor_level'), {1: Decimal(-1)})

    def test_with_no_field_named_no_location_has_a_level(self):
        self.assertEqual(location_levels([location(1, 'G', floor_level=0)], ''), {})


class EstateTestCase(SimpleTestCase):
    """A tower with four storeys and a room, and a main building with one storey."""

    def setUp(self):
        self.tower = location(1, 'Tower')
        self.basement = location(2, 'B1', self.tower)
        self.ground = location(3, 'G', self.tower)
        self.upper = location(4, '1', self.tower)
        self.mezzanine = location(5, 'M', self.tower)
        self.room = location(6, 'Room 101', self.basement)
        self.main_building = location(7, 'Main building')
        self.main_ground = location(8, 'Main G', self.main_building)
        storeys = (self.basement, self.ground, self.upper, self.mezzanine)
        self.locations = {
            loc.pk: loc for loc in (self.tower, *storeys, self.room, self.main_building, self.main_ground)
        }
        self.levels = {2: Decimal(-1), 3: Decimal(0), 4: Decimal(1), 5: Decimal('0.5'), 8: Decimal(0)}

    def group(self, cards, levels=None, within=None):
        return file_cards(cards, self.locations, self.levels if levels is None else levels, within=within)


class GroupFloorsTest(EstateTestCase):
    def test_a_site_with_no_level_keeps_one_grid_in_the_order_given(self):
        # A datacentre filed hall > cage: no level, so no hall becomes a building.
        cards = [card(10, 'Tower', location=self.tower), card(11, 'B1', location=self.basement)]
        index = self.group(cards, levels={})
        self.assertEqual(index.plans, cards)
        self.assertEqual(index.buildings, [])

    def test_a_floor_bound_to_the_site_is_a_plan_of_the_site(self):
        site_plan = card(12, 'Campus plan', site=1)
        index = self.group([site_plan])
        self.assertEqual(index.plans, [site_plan])
        self.assertEqual(index.buildings, [])

    def test_a_floor_under_no_storey_is_a_plan_of_its_building(self):
        section = card(13, 'Section', location=self.tower)
        (building,) = self.group([section]).buildings
        self.assertIs(building.location, self.tower)
        self.assertEqual(building.plans, [section])
        self.assertEqual(building.storeys, [])

    def test_storeys_are_listed_from_the_top_down(self):
        # The mezzanine's name sorts last, so only its level can put it between G and 1.
        cards = [
            card(20, 'Basement', location=self.basement),
            card(21, 'M', location=self.mezzanine),
            card(22, 'Upper', location=self.upper),
            card(23, 'G', location=self.ground),
        ]
        (building,) = self.group(cards).buildings
        self.assertEqual([storey.location.name for storey in building.storeys], ['1', 'M', 'G', 'B1'])
        self.assertEqual([storey.level for storey in building.storeys], [1, Decimal('0.5'), 0, -1])

    def test_two_storeys_on_one_level_are_both_kept_in_name_order(self):
        # Two wings, or two cages of one hall, on the same level.
        self.levels[5] = Decimal(0)
        cards = [card(24, 'M plan', location=self.mezzanine), card(25, 'G plan', location=self.ground)]
        (building,) = self.group(cards).buildings
        self.assertEqual([storey.location.name for storey in building.storeys], ['G', 'M'])

    def test_a_room_is_listed_under_the_storey_above_it(self):
        mdc = card(30, 'MDC', location=self.room)
        (building,) = self.group([mdc]).buildings
        (storey,) = building.storeys
        self.assertIs(storey.location, self.basement)
        self.assertEqual(storey.cards, [mdc])

    def test_a_location_with_a_level_inside_a_storey_is_a_storey_of_its_own(self):
        gallery = location(9, 'Gallery', self.ground)
        self.locations[9] = gallery
        self.levels[9] = Decimal('0.5')
        cards = [card(31, 'G plan', location=self.ground), card(32, 'Gallery plan', location=gallery)]
        (building,) = self.group(cards).buildings
        self.assertEqual([storey.location.name for storey in building.storeys], ['Gallery', 'G'])

    def test_buildings_are_in_name_order(self):
        cards = [card(40, 'A', location=self.tower), card(41, 'B', location=self.main_building)]
        in_order = [building.location.name for building in self.group(cards).buildings]
        self.assertEqual(in_order, ['Main building', 'Tower'])

    def test_a_root_location_with_a_level_is_a_storey_of_no_building(self):
        # A small site whose locations are its storeys, with no building above them.
        hall = location(50, 'Hall')
        corner = location(51, 'Corner', hall)
        cards = [card(52, 'Corner room', location=corner), card(53, 'Ground floor', location=hall)]
        (building,) = file_cards(cards, {50: hall, 51: corner}, {50: Decimal(0)}).buildings
        self.assertIsNone(building.location)
        (storey,) = building.storeys
        self.assertIs(storey.location, hall)
        self.assertEqual(names(storey.cards), ['Corner room', 'Ground floor'])

    def test_the_storeys_of_no_building_come_after_the_buildings(self):
        # First, they would sit under the site plans' heading as if they were site plans.
        hall = location(50, 'Annex hall')
        self.locations[50] = hall
        self.levels[50] = Decimal(0)
        cards = [card(54, 'Annex', location=hall), card(55, 'Upper', location=self.upper)]
        self.assertEqual([building.location for building in self.group(cards).buildings], [self.tower, None])

    def test_the_site_plans_are_headed_only_above_a_headed_building(self):
        hall = location(50, 'Annex hall')
        site_plan = card(56, 'Campus plan', site=1)
        alone = file_cards([site_plan, card(57, 'Annex', location=hall)], {50: hall}, {50: Decimal(0)})
        self.assertFalse(alone.plans_headed)
        self.assertTrue(self.group([site_plan, card(58, 'Upper', location=self.upper)]).plans_headed)

    def test_a_floor_whose_building_the_reader_may_not_see_is_still_listed(self):
        # The building is missing from the locations the reader may view, so nothing can name it,
        # but the room the reader may open is not dropped.
        del self.locations[self.tower.pk]
        loose = card(60, 'Hidden building room', location=self.basement)
        self.assertEqual(self.group([loose]).loose, [loose])

    def test_a_floor_whose_own_location_the_reader_may_not_see_is_still_listed(self):
        # Filed under its location, the floor would put that location's name in a heading.
        del self.locations[self.tower.pk]
        plan = card(61, 'Building plan', location=self.tower)
        index = self.group([plan])
        self.assertEqual(index.loose, [plan])
        self.assertEqual(index.buildings, [])


class HeadingsTest(EstateTestCase):
    """Which storeys get a heading: every one, but the one a location's tab is about."""

    def runs(self, building):
        return [(run.storey and run.storey.location.name, names(run.cards)) for run in building.groups]

    def test_a_storey_holding_only_its_own_plan_has_a_heading(self):
        # Joined to the run before it, its card read as one more plan of the building.
        cards = [card(70, 'G', location=self.ground), card(71, 'Upper hall', location=self.upper)]
        (building,) = self.group(cards).buildings
        self.assertEqual(self.runs(building), [('1', ['Upper hall']), ('G', ['G'])])
        self.assertEqual([run.scope for run in building.groups], [self.upper, self.ground])

    def test_a_storey_with_more_than_its_own_plan_has_a_heading(self):
        cards = [card(72, 'G east', location=self.ground), card(73, 'G west', location=self.ground)]
        (building,) = self.group(cards).buildings
        (group,) = building.groups
        self.assertIs(group.storey.location, self.ground)
        self.assertIs(group.scope, self.ground)

    def test_a_storey_whose_only_plan_is_a_rooms_has_a_heading(self):
        (building,) = self.group([card(74, 'MDC', location=self.room)]).buildings
        (group,) = building.groups
        self.assertIs(group.storey.location, self.basement)

    def test_the_building_plans_come_first_then_each_storey_under_its_heading(self):
        cards = [
            card(75, 'Section', location=self.tower),
            card(76, 'Upper hall', location=self.upper),
            card(77, 'G east', location=self.ground),
            card(78, 'G west', location=self.ground),
            card(79, 'Basement', location=self.basement),
        ]
        (building,) = self.group(cards).buildings
        runs = [(None, ['Section']), ('1', ['Upper hall']), ('G', ['G east', 'G west']), ('B1', ['Basement'])]
        self.assertEqual(self.runs(building), runs)
        self.assertIs(building.groups[0].scope, self.tower)

    def test_a_page_of_a_location_heads_nothing_it_already_shows(self):
        # The tab of the ground floor: its building and itself are in the page's title and way up.
        cards = [card(80, 'G east', location=self.ground), card(81, 'G west', location=self.ground)]
        (building,) = self.group(cards, within=self.ground.pk).buildings
        self.assertFalse(building.headed)
        (group,) = building.groups
        self.assertIsNone(group.storey)
        self.assertIs(group.scope, self.ground)

    def test_a_rooms_tab_does_not_name_the_room_on_its_cards(self):
        (building,) = self.group([card(83, 'MDC', location=self.room)], within=self.room.pk).buildings
        (group,) = building.groups
        self.assertIs(group.scope, self.room)

    def test_a_building_heads_its_storeys_on_the_site_page(self):
        (building,) = self.group([card(82, 'G', location=self.ground)]).buildings
        self.assertTrue(building.headed)
