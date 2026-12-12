"""
The floor layout of the REST API: the drawing the floor page shows, as data for a renderer of one's own.
"""

from dcim.models import Location
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.models import LocationPlacement
from netbox_spatial_lens.tests.base import (
    LensTestCase,
    grant,
    make_device,
    make_floor,
    make_rack,
    place,
    rectangle_outline,
)


def bound(floor, location):
    floor.site, floor.location = None, location
    floor.save()
    return floor


class LayoutApiTest(LensTestCase):
    """A site plan with two buildings and no racks, and the room of one building with a rack and a cage."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tower = Location.objects.create(site=cls.site, name='Tower', slug='tower')
        cls.annex = Location.objects.create(site=cls.site, name='Annex', slug='annex')
        cls.cage = Location.objects.create(site=cls.site, name='Cage', slug='cage', parent=cls.tower)
        cls.plan = make_floor(cls.site, name='Site plan', width=40, depth=20)
        LocationPlacement.objects.create(floor=cls.plan, location=cls.tower, points=rectangle_outline(0, 0, 1500, 1000))
        LocationPlacement.objects.create(
            floor=cls.plan, location=cls.annex, points=rectangle_outline(2000, 0, 1500, 1000)
        )
        # A quarter full and fed by nothing: Space has a reading, the default Power has none.
        cls.room = bound(make_floor(cls.site, name='Tower room', width=20, depth=10), cls.tower)
        rack = make_rack(cls.site, name='R1', u_height=40, location=cls.cage)
        make_device(cls.site, rack, 'server', cls.role, cls.manufacturer, position=1, u_height=10)
        place(cls.room, rack, x=500, y=500)
        LocationPlacement.objects.create(floor=cls.room, location=cls.cage, points=rectangle_outline(0, 0, 1000, 1000))

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)

    def layout(self, floor, query=''):
        response = self.client.get(
            f'{reverse("plugins-api:netbox_spatial_lens-api:floor-layout", args=[floor.pk])}{query}'
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def page(self, floor, query=''):
        return self.client.get(f'{floor.get_absolute_url()}{query}').context

    def test_a_plan_with_no_racks_sends_its_areas_as_the_page_draws_them(self):
        layout, page = self.layout(self.plan), self.page(self.plan)
        self.assertEqual(layout['racks'], [])
        self.assertEqual(layout['colouring']['colours'], 'areas')
        self.assertEqual(layout['colouring']['name'], page['colouring'].name)
        drawn = {area.location.pk: area for area in page['areas']}
        self.assertEqual([area['location_id'] for area in layout['areas']], list(drawn))
        for area in layout['areas']:
            expected = drawn[area['location_id']]
            self.assertEqual(area['name'], expected.location.name)
            self.assertEqual(area['points'], expected.points)
            self.assertEqual(
                (area['colour'], area['label'], area['band']), (expected.colour, expected.label, expected.band)
            )
            self.assertTrue(area['filled'])
            self.assertEqual(area['url'], expected.url)
            self.assertEqual(area['facts'], [list(fact) for fact in expected.facts])
            label = expected.name_label
            self.assertEqual(
                area['name_label'],
                {'lines': label.lines, 'x': label.x, 'y': label.y, 'size': label.size, 'leader': None},
            )

    def test_the_legend_counts_the_areas_where_they_lead(self):
        legend = self.layout(self.plan)['colouring']['legend']
        self.assertEqual(sum(entry['count'] for entry in legend), 2)

    def test_among_racks_an_area_wears_the_racks_colouring_in_its_outline(self):
        layout = self.layout(self.room, '?colour=space')
        self.assertEqual(layout['colouring']['colours'], 'racks')
        (area,) = layout['areas']
        self.assertFalse(area['filled'])
        self.assertIn('used', area['label'])

    def test_a_default_with_no_reading_gives_way_as_on_the_page(self):
        layout, page = self.layout(self.room), self.page(self.room)
        self.assertEqual(layout['colouring']['name'], page['colouring'].name)
        self.assertEqual(layout['colouring']['gave_way'], 'power')
        self.assertEqual(layout['racks'][0]['label'], page['placed_racks'][0].label)

    def test_a_colouring_named_in_the_query_is_kept(self):
        layout = self.layout(self.room, '?colour=power')
        self.assertEqual(layout['colouring']['name'], 'power')
        self.assertIsNone(layout['colouring']['gave_way'])

    def test_an_area_the_reader_may_not_view_is_left_out(self):
        self.user.is_superuser = False
        self.user.save()
        for model in ('netbox_spatial_lens.floor', 'netbox_spatial_lens.locationplacement', 'dcim.site'):
            grant(self.user, model)
        grant(self.user, 'dcim.location', constraints={'name': 'Tower'})
        self.assertEqual([area['name'] for area in self.layout(self.plan)['areas']], ['Tower'])

    def test_the_areas_cost_the_same_however_many_there_are(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:floor-layout', args=[self.plan.pk])

        def cost():
            self.client.get(url)
            with CaptureQueriesContext(connection) as captured:
                self.client.get(url)
            return len(captured.captured_queries)

        two = cost()
        for n in range(3):
            building = Location.objects.create(site=self.site, name=f'Wing {n}', slug=f'wing-{n}')
            LocationPlacement.objects.create(
                floor=self.plan, location=building, points=rectangle_outline(n * 1000, 1200, 800, 600)
            )
        self.assertEqual(cost(), two)
