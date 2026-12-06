"""
Every page with a drawing, opened in Chromium: it draws, and the console stays free of errors.

A script that throws leaves a page that renders on the server and stays blank in the browser,
which no other test can see.
"""

from django.conf import settings
from django.test import override_settings
from django.urls import reverse

from netbox_spatial_lens.tests.base import DEVICES_READY, BrowserTestCase, make_device, make_floor, make_rack, place

DRAWN_3D = "document.querySelector('[data-lens-3d-controls]')?.hidden === false"
DRAWN_2D = 'document.querySelector(\'[data-lens-floor-panel="2d"]\')?.hidden === false'


def without_3d() -> dict:
    config = {**settings.PLUGINS_CONFIG['netbox_spatial_lens'], 'three_base': ''}
    return {**settings.PLUGINS_CONFIG, 'netbox_spatial_lens': config}


class PagesDrawTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.site.latitude, self.site.longitude = 48.85, 2.35
        self.site.save()
        self.floor = make_floor(self.site)
        self.rack = make_rack(self.site, name='R1', u_height=12)
        place(self.floor, self.rack, x=200, y=200)
        make_device(self.site, self.rack, 'server', self.role, self.manufacturer, position=1, u_height=2)

    def assert_draws(self, path: str, drawn: str):
        page = self.open(path)
        self.wait_for(page, drawn)
        self.assertEqual(self.console_errors(page), [])
        return page

    def test_the_world_map_draws(self):
        self.assert_draws(
            reverse('plugins:netbox_spatial_lens:world'),
            "document.querySelector('[data-lens-map-message]')?.hidden === true",
        )

    def test_the_site_page_draws(self):
        self.assert_draws(
            reverse('dcim:site_lens', args=[self.site.pk]), "document.querySelector('.lens-floor') !== null"
        )

    def test_the_floor_draws_in_3d(self):
        self.assert_draws(self.floor.get_absolute_url(), DRAWN_3D)

    def test_the_floor_draws_in_2d(self):
        self.assert_draws(f'{self.floor.get_absolute_url()}#view=2d', DRAWN_2D)

    def test_the_devices_view_draws_an_empty_rack_and_names_a_device_without_images(self):
        place(self.floor, make_rack(self.site, name='R2', u_height=12), x=500, y=200)
        page = self.assert_draws(f'{self.floor.get_absolute_url()}#racks=devices&camera=top', DEVICES_READY)
        # Hovered from above, the device is found through the triangles of its rack's batch.
        found = page.evaluate("""async () => {
          const canvas = [...document.querySelectorAll('[data-lens-3d] canvas')]
            .find((node) => node.getBoundingClientRect().width > 300);
          const box = canvas.getBoundingClientRect();
          for (let fy = 0.05; fy < 1; fy += 0.02) {
            for (let fx = 0.05; fx < 1; fx += 0.02) {
              canvas.dispatchEvent(new PointerEvent('pointermove', {
                bubbles: true, pointerType: 'mouse', clientX: box.x + box.width * fx, clientY: box.y + box.height * fy,
              }));
              await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
              const tip = document.querySelector('[data-lens-3d] [data-lens-3d-tip]');
              if (tip && !tip.hidden && tip.innerText.startsWith('server')) return tip.innerText;
            }
          }
          return null;
        }""")
        self.assertIsNotNone(found, 'no card names the device under the pointer')
        self.assertEqual(found.split('\n')[:2], ['server', 'in R1'])
        self.assertEqual(self.console_errors(page), [])

    def test_the_rack_draws(self):
        self.assert_draws(reverse('dcim:rack_lens', args=[self.rack.pk]), DRAWN_3D)

    def test_the_layout_editor_opens(self):
        self.assert_draws(
            reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]),
            "document.querySelector('[data-lens-save]') !== null && document.readyState === 'complete'",
        )

    def test_the_layer_form_opens(self):
        self.assert_draws(
            reverse('plugins:netbox_spatial_lens:floorlayer_add'),
            'document.querySelector(\'input[type="file"][name="file"]\')?.accept.includes(\'.pdf\')',
        )

    def test_with_3d_turned_off_the_floor_opens_in_2d_and_the_rack_says_why(self):
        with override_settings(PLUGINS_CONFIG=without_3d()):
            page = self.assert_draws(self.floor.get_absolute_url(), DRAWN_2D)
            self.assertTrue(page.evaluate('document.querySelector(\'[data-lens-floor-view="3d"]\').disabled'))
            page = self.open(reverse('dcim:rack_lens', args=[self.rack.pk]))
            self.wait_for(page, "document.querySelector('[data-lens-3d-message]')?.textContent.includes('three_base')")
            self.assertEqual(self.console_errors(page), [])
