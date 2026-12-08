"""
The JSON the pages and the API hand to the scripts, checked against the schemas in `contracts/`.

The scripts are type-checked against the same schemas, so a field renamed or dropped in Python
fails here instead of on a reader's screen.
"""

from dcim.models import Location, RackReservation, Site
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.models import LocationPlacement
from netbox_spatial_lens.tests.base import (
    LensTestCase,
    assert_matches_schema,
    cable,
    grant,
    make_device,
    make_floor,
    make_rack,
    page_json,
    place,
    rectangle_outline,
)


class ContractTest(LensTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.site.latitude, cls.site.longitude = 48.85, 2.35
        cls.site.save()
        Site.objects.create(name='Far site', slug='far-site', latitude=51.5, longitude=-0.12)
        cls.floor = make_floor(cls.site)
        cls.rack = make_rack(cls.site, name='R1', u_height=12)
        cls.other = make_rack(cls.site, name='R2', u_height=12)
        place(cls.floor, cls.rack, x=100, y=100)
        place(cls.floor, cls.other, x=300, y=100, rotation=180)
        a = make_device(cls.site, cls.rack, 'a', cls.role, cls.manufacturer, position=1, interfaces=1)
        b = make_device(
            cls.site, cls.other, 'b', cls.switch_role, cls.manufacturer, position=2, interfaces=1, face='rear'
        )
        cable(a.interfaces.first(), b.interfaces.first())
        cls.interface = a.interfaces.first()
        cls.empty_rack = make_rack(cls.site, name='Empty', u_height=42)
        hall = Location.objects.create(site=cls.site, name='Hall', slug='hall')
        LocationPlacement.objects.create(floor=cls.floor, location=hall, points=rectangle_outline(50, 50, 400, 300))

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)

    def rack_page(self, rack):
        return self.client.get(reverse('dcim:rack_lens', args=[rack.pk]))

    def test_the_floor_config_matches_its_schema(self):
        for query in ({'colour': 'space'}, {'colour': 'role', 'runs': '1'}):
            response = self.client.get(self.floor.get_absolute_url(), query)
            assert_matches_schema(self, 'floor3d_config', page_json(response, 'lens-floor3d-config'))

    def test_the_rack_config_matches_its_schema(self):
        RackReservation.objects.create(rack=self.rack, units=[10, 11], user=self.user, description='Spare')
        for rack in (self.rack, self.empty_rack):
            assert_matches_schema(self, 'rack3d_config', page_json(self.rack_page(rack), 'lens-rack3d-config'))

    def test_the_rack_panel_config_matches_its_schema(self):
        assert_matches_schema(self, 'rack_panel_config', page_json(self.rack_page(self.rack), 'lens-rack-config'))

    def test_the_map_config_matches_its_schema(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:world'))
        assert_matches_schema(self, 'map_config', page_json(response, 'lens-map-config'))

    def test_the_editor_config_matches_its_schema(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        assert_matches_schema(self, 'editor_config', page_json(response, 'lens-editor-config'))

    def test_a_floor_with_an_area_matches_its_schema(self):
        config = page_json(self.client.get(self.floor.get_absolute_url()), 'lens-floor3d-config')
        self.assertEqual([area['name'] for area in config['scene']['areas']], ['Hall'])
        assert_matches_schema(self, 'floor3d_config', config)

    def test_the_areas_config_matches_its_schema(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        assert_matches_schema(self, 'areas_config', page_json(response, 'lens-areas-config'))

    def test_the_layer_upload_config_matches_its_schema(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floorlayer_add'))
        assert_matches_schema(self, 'layer_upload_config', page_json(response, 'lens-layer-upload-config'))

    def test_the_floor_devices_answer_matches_its_schema(self):
        url = reverse('plugins-api:netbox_spatial_lens-api:floor-devices', args=[self.floor.pk])
        assert_matches_schema(self, 'floor_devices', self.client.get(url).json())

    def test_the_trace_answer_matches_its_schema(self):
        url = reverse(
            'plugins:netbox_spatial_lens:trace',
            kwargs={'termination_type': 'dcim.interface', 'termination_id': self.interface.pk},
        )
        assert_matches_schema(self, 'trace', self.client.get(url).json())

    def test_a_reader_who_sees_one_rack_gets_answers_that_still_match(self):
        reader = create_test_user('reader')
        for model in ('netbox_spatial_lens.floor', 'netbox_spatial_lens.rackplacement', 'dcim.site', 'dcim.cable'):
            grant(reader, model)
        grant(reader, 'dcim.rack', constraints={'name': 'R1'})
        grant(reader, 'dcim.device', constraints={'name': 'a'})
        grant(reader, 'dcim.interface', constraints={'device__name': 'a'})
        self.client.force_login(reader)
        response = self.client.get(self.floor.get_absolute_url(), {'runs': '1'})
        assert_matches_schema(self, 'floor3d_config', page_json(response, 'lens-floor3d-config'))
        url = reverse('plugins-api:netbox_spatial_lens-api:floor-devices', args=[self.floor.pk])
        assert_matches_schema(self, 'floor_devices', self.client.get(url).json())
        url = reverse(
            'plugins:netbox_spatial_lens:trace',
            kwargs={'termination_type': 'dcim.interface', 'termination_id': self.interface.pk},
        )
        assert_matches_schema(self, 'trace', self.client.get(url).json())

    def test_a_renamed_or_missing_field_fails(self):
        config = page_json(self.rack_page(self.rack), 'lens-rack3d-config')
        config['scene']['devices'][0]['assetTagged'] = config['scene']['devices'][0].pop('assetTag')
        with self.assertRaises(AssertionError):
            assert_matches_schema(self, 'rack3d_config', config)
        config = page_json(self.rack_page(self.rack), 'lens-rack3d-config')
        del config['colours']['reserved']
        with self.assertRaises(AssertionError):
            assert_matches_schema(self, 'rack3d_config', config)
