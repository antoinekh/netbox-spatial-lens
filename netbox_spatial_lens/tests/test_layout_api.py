"""
The floor layout of the REST API: the drawing the floor page shows, as data for a renderer of one's own.
"""

from dcim.models import Location
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.models import LocationPlacement
from netbox_spatial_lens.tests.base import (
    LensTestCase,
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

    def test_a_default_with_no_reading_gives_way_as_on_the_page(self):
        layout, page = self.layout(self.room), self.page(self.room)
        self.assertEqual(layout['colouring']['name'], page['colouring'].name)
        self.assertEqual(layout['colouring']['gave_way'], 'power')
        self.assertEqual(layout['racks'][0]['label'], page['placed_racks'][0].label)

    def test_a_colouring_named_in_the_query_is_kept(self):
        layout = self.layout(self.room, '?colour=power')
        self.assertEqual(layout['colouring']['name'], 'power')
        self.assertIsNone(layout['colouring']['gave_way'])
