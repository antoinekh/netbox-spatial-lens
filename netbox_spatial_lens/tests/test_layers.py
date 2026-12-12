"""
Background images under the racks.

The model's job is to hold one image and where it sits in the room; the view's job is to draw
the enabled ones, in order, beneath everything else.
"""

import copy

from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.urls import reverse
from utilities.testing import create_test_user

from netbox_spatial_lens.models import FloorLayer
from netbox_spatial_lens.tests.base import LensTestCase, grant, make_floor, make_rack, place


class FloorLayerTest(LensTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.floor = make_floor(cls.site, width=20, depth=20)

    def layer(self, name='Plan', **kwargs):
        fields = {'external_url': 'https://example.invalid/plan.png', 'width': 2000, 'height': 2000}
        fields.update(kwargs)
        return FloorLayer.objects.create(floor=self.floor, name=name, **fields)

    def test_a_layer_needs_a_file_or_a_url(self):
        with self.assertRaises(ValidationError):
            FloorLayer(floor=self.floor, name='Empty', width=100, height=100).clean()

    def test_a_layer_cannot_have_both(self):
        # Two sources would leave the drawing to guess which one the operator meant.
        layer = FloorLayer(
            floor=self.floor,
            name='Both',
            file='netbox-spatial-lens/plan.png',
            external_url='https://example.invalid/plan.png',
            width=100,
            height=100,
        )
        with self.assertRaises(ValidationError):
            layer.clean()

    def test_a_layer_with_no_size_is_refused(self):
        for width, height in ((0, 100), (100, 0), (-50, 100)):
            layer = FloorLayer(
                floor=self.floor, name='Flat', external_url='https://example.invalid/p.png', width=width, height=height
            )
            with self.subTest(width=width, height=height), self.assertRaises(ValidationError):
                layer.full_clean()

    def test_the_centre_is_derived_from_the_corner_and_the_size(self):
        layer = self.layer(x=100, y=200, width=400, height=600)
        self.assertEqual((layer.centre_x, layer.centre_y), (300, 500))


class FloorLayerViewTest(LensTestCase):
    """
    That the floor page actually draws them, and draws them under the racks.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.floor = make_floor(cls.site, width=20, depth=20)
        place(cls.floor, make_rack(cls.site, name='RA'))

    def setUp(self):
        self.user = create_test_user()
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)

    def floor_page(self, **params):
        url = reverse('plugins:netbox_spatial_lens:floor', args=[self.floor.pk])
        return self.client.get(url, params)

    def test_an_enabled_layer_is_drawn(self):
        FloorLayer.objects.create(
            floor=self.floor,
            name='Plan',
            external_url='https://example.invalid/plan.png',
            width=2000,
            height=2000,
        )
        body = self.floor_page().content.decode()
        self.assertIn('https://example.invalid/plan.png', body)
        # Under the racks, or the drawing hides the thing the page is about.
        self.assertLess(body.index('lens-layers'), body.index('lens-racks'))

    def test_a_disabled_layer_is_not(self):
        FloorLayer.objects.create(
            floor=self.floor,
            name='Old plan',
            external_url='https://example.invalid/old.png',
            width=100,
            height=100,
            enabled=False,
        )
        self.assertNotIn('https://example.invalid/old.png', self.floor_page().content.decode())

    def test_a_layer_posted_as_a_form_is_drawn_unless_it_is_switched_off(self):
        # Multipart, as an upload always is: a form leaves out a field it does not set, and names a
        # nested object's fields one by one.
        url = reverse('plugins-api:netbox_spatial_lens-api:floorlayer-list')
        plan = {
            'floor.id': self.floor.pk,
            'external_url': 'https://example.invalid/plan.png',
            'width': 2000,
            'height': 2000,
        }
        for fields, drawn in (({'name': 'Plan'}, True), ({'name': 'Old plan', 'enabled': 'false'}, False)):
            response = self.client.post(url, {**plan, **fields})
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(FloorLayer.objects.get(pk=response.json()['id']).enabled, drawn)

    def test_the_3d_floor_is_given_the_enabled_layers_in_millimetres(self):
        # The plan places a layer in centimetres and the 3D scene is built in millimetres.
        FloorLayer.objects.create(
            floor=self.floor,
            name='Plan',
            external_url='https://example.invalid/plan.png',
            x=50,
            y=20,
            width=2000,
            height=1000,
            rotation=90,
            opacity=0.5,
        )
        FloorLayer.objects.create(
            floor=self.floor,
            name='Old plan',
            external_url='https://example.invalid/old.png',
            width=100,
            height=100,
            enabled=False,
        )
        self.assertEqual(
            self.floor_page().context['floor3d_config']['scene']['layers'],
            [
                {
                    'source': 'https://example.invalid/plan.png',
                    'x': 500.0,
                    'y': 200.0,
                    'width': 20000.0,
                    'height': 10000.0,
                    'rotation': 90.0,
                    'opacity': 0.5,
                }
            ],
        )

    def test_the_3d_floor_stacks_the_layers_in_the_order_of_the_plan(self):
        for name, weight in (('Photo', 200), ('Drawing', 50)):
            FloorLayer.objects.create(
                floor=self.floor,
                name=name,
                external_url=f'https://example.invalid/{name.lower()}.png',
                width=100,
                height=100,
                weight=weight,
            )
        sources = [layer['source'] for layer in self.floor_page().context['floor3d_config']['scene']['layers']]
        self.assertEqual(sources, ['https://example.invalid/drawing.png', 'https://example.invalid/photo.png'])

    def editor_page(self):
        return self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))

    def test_the_editor_lists_a_disabled_layer_so_it_can_be_switched_on(self):
        layer = FloorLayer.objects.create(
            floor=self.floor,
            name='Old plan',
            external_url='https://example.invalid/old.png',
            width=100,
            height=100,
            enabled=False,
        )
        response = self.editor_page()
        self.assertContains(response, f'data-lens-layer="{layer.pk}"')
        self.assertContains(response, 'data-enabled="false"')
        self.assertContains(response, reverse('plugins-api:netbox_spatial_lens-api:floorlayer-detail', args=[layer.pk]))

    def test_the_editor_offers_no_layer_tools_without_the_permission_to_change_one(self):
        FloorLayer.objects.create(
            floor=self.floor,
            name='Old plan',
            external_url='https://example.invalid/old.png',
            width=100,
            height=100,
            enabled=False,
        )
        self.user.is_superuser = False
        self.user.save()
        grant(self.user, 'netbox_spatial_lens.floor')
        grant(self.user, 'netbox_spatial_lens.floorlayer')
        grant(self.user, 'netbox_spatial_lens.rackplacement', actions=('view', 'change'))
        response = self.editor_page()
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-lens-layers')
        self.assertNotContains(response, 'https://example.invalid/old.png')

    def test_the_layer_form_is_told_where_pdfjs_is(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floorlayer_add'))
        self.assertContains(response, 'pdfjs-dist')

    def test_the_layer_form_converts_nothing_when_pdfjs_is_turned_off(self):
        # A copy of every plugin's settings: another installed plugin, such as netbox-branching,
        # reads its own settings while the form is drawn.
        config = copy.deepcopy(settings.PLUGINS_CONFIG)
        config['netbox_spatial_lens']['pdfjs_base'] = ''
        with override_settings(PLUGINS_CONFIG=config):
            response = self.client.get(reverse('plugins:netbox_spatial_lens:floorlayer_add'))
        self.assertContains(response, '"pdfjsBase": ""')

    def test_cable_runs_are_off_until_they_are_asked_for(self):
        self.assertNotIn('lens-floor-runs', self.floor_page().content.decode())
        self.assertIn('runs=1', self.floor_page().content.decode())


def _image_bytes(image_format: str) -> bytes:
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new('RGB', (4, 3), '#ffffff').save(out, format=image_format)
    return out.getvalue()


class LayerUploadTest(LensTestCase):
    """
    What a background layer will take as an upload: the raster images a browser draws, and
    nothing that NetBox's own address could serve as a page or as a script.
    """

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.floor = make_floor(cls.site, width=20, depth=20)

    def upload(self, name: str, content: bytes) -> FloorLayer:
        from django.core.files.uploadedfile import SimpleUploadedFile

        layer = FloorLayer(floor=self.floor, name=name, width=100, height=100)
        layer.file = SimpleUploadedFile(name, content)
        return layer

    def test_the_usual_image_formats_are_accepted(self):
        for name, image_format in (('plan.png', 'PNG'), ('photo.jpg', 'JPEG'), ('scan.webp', 'WEBP'), ('a.gif', 'GIF')):
            with self.subTest(name=name):
                self.upload(name, _image_bytes(image_format)).full_clean()

    def assert_file_refused(self, layer: FloorLayer) -> None:
        # On the file itself: a refusal for some other field would pass for the wrong reason.
        with self.assertRaises(ValidationError) as caught:
            layer.full_clean()
        self.assertEqual(list(caught.exception.message_dict), ['file'])

    def test_a_page_named_like_an_image_is_refused(self):
        self.assert_file_refused(self.upload('plan.png', b'<html><script>alert(1)</script></html>'))

    def test_an_svg_is_refused(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        self.assert_file_refused(self.upload('plan.svg', svg))

    def test_an_image_named_like_a_page_is_refused(self):
        # The web server picks the content type from the name, so this would be served as HTML.
        self.assert_file_refused(self.upload('plan.html', _image_bytes('PNG')))

    def test_a_layer_made_without_an_opacity_is_valid(self):
        # The default was the float 0.6, which the field's two-place rule refused.
        layer = FloorLayer(
            floor=self.floor,
            name='Plain',
            external_url='https://example.invalid/p.png',
            width=1,
            height=1,
        )
        layer.full_clean()

    def test_a_layer_stored_before_the_rule_stays_editable(self):
        layer = FloorLayer(
            floor=self.floor, name='Old', file='netbox-spatial-lens/floor-1/plan.svg', width=100, height=100
        )
        layer.full_clean()

    def test_the_demo_plan_is_a_png_of_the_room_shape(self):
        from io import BytesIO

        from PIL import Image

        from netbox_spatial_lens.management.commands.lens_enrich import Command

        with Image.open(BytesIO(Command()._plan_png(750, 1208, 17))) as image:
            self.assertEqual(image.format, 'PNG')
            self.assertEqual(image.size, (1500, 2416))


class LayerVisibilityTest(LensTestCase):
    """A background layer the reader may not view is drawn nowhere, as on the site page."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.floor = make_floor(cls.site, width=20, depth=20)
        place(cls.floor, make_rack(cls.site, name='RA'))
        for name in ('Plan', 'Secret'):
            FloorLayer.objects.create(
                floor=cls.floor, name=name, external_url=f'https://example.invalid/{name}.png', width=2000, height=2000
            )

    def setUp(self):
        self.user = create_test_user()
        self.client.force_login(self.user)
        for model in ('dcim.site', 'dcim.rack', 'dcim.device', 'netbox_spatial_lens.floor'):
            grant(self.user, model)
        grant(self.user, 'netbox_spatial_lens.rackplacement', actions=('view', 'change'))
        grant(self.user, 'netbox_spatial_lens.floorlayer', actions=('view', 'change'), constraints={'name': 'Plan'})

    def test_the_floor_page_draws_only_the_layers_the_reader_may_view(self):
        response = self.client.get(self.floor.get_absolute_url())
        self.assertContains(response, 'https://example.invalid/Plan.png')
        self.assertNotContains(response, 'https://example.invalid/Secret.png')
        scene = response.context['floor3d_config']['scene']
        self.assertEqual([layer['source'] for layer in scene['layers']], ['https://example.invalid/Plan.png'])

    def test_the_editor_lists_only_the_layers_the_reader_may_view(self):
        response = self.client.get(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.assertContains(response, 'https://example.invalid/Plan.png')
        self.assertNotContains(response, 'https://example.invalid/Secret.png')

    def test_the_layout_api_sends_only_the_layers_the_reader_may_view(self):
        response = self.client.get(reverse('plugins-api:netbox_spatial_lens-api:floor-layout', args=[self.floor.pk]))
        self.assertEqual([layer['name'] for layer in response.json()['layers']], ['Plan'])
