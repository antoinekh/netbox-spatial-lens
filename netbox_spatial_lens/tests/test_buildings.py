"""
A site as buildings and storeys, read from its location tree.

NetBox has no type on a location and no number on a storey, so both are read: a root location
is a building, the level under it a storey, and the storey's place in the building comes from
its name. Tested on stand-in objects, because none of it touches the database.
"""

from types import SimpleNamespace

from django.test import SimpleTestCase, override_settings

from netbox_spatial_lens.buildings import TOP_STOREY, group_floors, storey_level


class StoreyLevelTest(SimpleTestCase):
    """The names found on real estates, in German, French and Italian, and what each one means."""

    def assertLevels(self, expected: dict) -> None:
        for name, level in expected.items():
            with self.subTest(name=name):
                self.assertEqual(storey_level(name), level)

    def test_german_storeys(self):
        self.assertLevels(
            {
                'EG': 0,
                'EG (00)': 0,
                'EG?': 0,
                '1.OG': 1,
                '14.OG': 14,
                '3.OG Ost': 3,
                '6.OG (Dachgeschoss)': 6,
                '1. OG': 1,
                'OG': 1,
                '1.UG': -1,
                '1.UG/Z-A': -1,
                '6.UG': -6,
                'UG': -1,
            }
        )

    def test_the_roof_storey_is_above_every_numbered_one(self):
        self.assertEqual(storey_level('DG'), TOP_STOREY)
        self.assertGreater(storey_level('DG'), storey_level('14.OG'))

    def test_french_storeys(self):
        self.assertLevels(
            {
                'rez-de-chaussée': 0,
                '1er': 1,
                '2ème': 2,
                '3e': 3,
                'N-1': -1,
                'N00': 0,
                'N08': 8,
            }
        )

    def test_the_lower_ground_floor_is_below_the_upper_one(self):
        lower = storey_level('rez-de-chaussée inférieur')
        upper = storey_level('rez-de-chaussée supérieur')
        self.assertLess(lower, 0)
        self.assertGreater(upper, 0)
        self.assertLess(upper, storey_level('1er'))

    def test_italian_storeys(self):
        self.assertLevels({'PT': 0, 'P-1': -1, 'P-2': -2, 'P1': 1, 'P1.5': 1.5, 'P6': 6})

    def test_english_storeys(self):
        self.assertLevels({'Floor 2': 2, 'Level 3': 3, 'Ground': 0, '18': 18})

    def test_a_name_that_says_no_storey_has_no_level(self):
        # An intermediate storey could be anywhere, and the rest are not storeys at all: guessing
        # would put them in the wrong place, which is worse than putting them last.
        for name in ('ZW', 'ZG', 'Unknown Floor', 'Kommentatorentribüne', 'Sektor 4 / oberste Reihe', 'Technik Center'):
            with self.subTest(name=name):
                self.assertIsNone(storey_level(name))


def location(pk, name, parent=None, **custom_fields):
    return SimpleNamespace(pk=pk, name=name, parent_id=parent.pk if parent else None, custom_field_data=custom_fields)


def floor(pk, name, site=None, location=None):
    return SimpleNamespace(
        pk=pk,
        name=name,
        site_id=site,
        location_id=location.pk if location else None,
        location=location,
    )


class GroupFloorsTest(SimpleTestCase):
    def setUp(self):
        self.tc = location(1, 'Technik Center')
        self.ug = location(2, '1.UG', self.tc)
        self.eg = location(3, 'EG', self.tc)
        self.og = location(4, '1.OG', self.tc)
        self.zw = location(5, 'ZW', self.tc)
        self.room = location(6, 'TCU1/223 (MDC-TC)', self.ug)
        self.hall = location(7, 'Hauptgebäude')
        self.locations = {loc.pk: loc for loc in (self.tc, self.ug, self.eg, self.og, self.zw, self.room, self.hall)}

    def test_a_floor_bound_to_the_site_is_a_plan_of_the_site(self):
        areal = floor(10, 'ZHFER Areal', site=1)
        index = group_floors([areal], self.locations)
        self.assertEqual(index.plans, [areal])
        self.assertEqual(index.buildings, [])

    def test_a_floor_bound_to_a_building_is_a_plan_of_the_building(self):
        plan = floor(11, 'ZHFER Technik Center', location=self.tc)
        index = group_floors([plan], self.locations)
        (building,) = index.buildings
        self.assertIs(building.location, self.tc)
        self.assertEqual(building.plans, [plan])
        self.assertEqual(building.storeys, [])

    def test_storeys_are_listed_from_the_top_down_and_unknown_ones_last(self):
        floors = [
            floor(20, 'UG', location=self.ug),
            floor(21, 'ZW', location=self.zw),
            floor(22, 'OG', location=self.og),
            floor(23, 'EG', location=self.eg),
        ]
        (building,) = group_floors(floors, self.locations).buildings
        self.assertEqual([storey.location.name for storey in building.storeys], ['1.OG', 'EG', '1.UG', 'ZW'])

    def test_a_room_is_listed_under_its_storey(self):
        mdc = floor(30, 'MDC', location=self.room)
        (building,) = group_floors([mdc], self.locations).buildings
        (storey,) = building.storeys
        self.assertIs(storey.location, self.ug)
        self.assertEqual(storey.floors, [mdc])

    def test_buildings_are_in_name_order(self):
        floors = [floor(40, 'A', location=self.tc), floor(41, 'B', location=self.hall)]
        names = [building.location.name for building in group_floors(floors, self.locations).buildings]
        self.assertEqual(names, ['Hauptgebäude', 'Technik Center'])

    def test_a_root_location_named_as_a_storey_is_a_storey_of_no_building(self):
        # A small site whose locations are its storeys, with no building above them.
        eg = location(50, 'EG')
        index = group_floors([floor(51, 'Ground floor', location=eg)], {50: eg})
        (building,) = index.buildings
        self.assertIsNone(building.location)
        self.assertIs(building.storeys[0].location, eg)

    def test_a_floor_whose_building_the_reader_may_not_see_is_still_listed(self):
        # The building is missing from the locations the reader may view, so nothing can name it,
        # but the room the reader may open is not dropped.
        locations = dict(self.locations)
        del locations[self.tc.pk]
        loose = floor(60, 'Hidden building room', location=self.ug)
        index = group_floors([loose], locations)
        self.assertEqual(index.loose, [loose])

    def test_a_floor_whose_own_location_the_reader_may_not_see_is_still_listed(self):
        # Filed under its location, the floor would put that location's name in a heading.
        locations = dict(self.locations)
        del locations[self.tc.pk]
        plan = floor(61, 'Building plan', location=self.tc)
        index = group_floors([plan], locations)
        self.assertEqual(index.loose, [plan])
        self.assertEqual(index.buildings, [])

    @override_settings(PLUGINS_CONFIG={'netbox_spatial_lens': {'storey_custom_field': 'storey'}})
    def test_a_custom_field_puts_a_storey_where_its_name_cannot(self):
        mezzanine = location(70, 'ZW', self.tc, storey=0.5)
        locations = {**self.locations, 70: mezzanine}
        floors = [
            floor(71, 'M', location=mezzanine),
            floor(72, 'E', location=self.eg),
            floor(73, 'O', location=self.og),
        ]
        (building,) = group_floors(floors, locations).buildings
        self.assertEqual([storey.location.name for storey in building.storeys], ['1.OG', 'ZW', 'EG'])
