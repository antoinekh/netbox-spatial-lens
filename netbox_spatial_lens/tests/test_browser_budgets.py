"""
What drawing a floor in 3D costs the GPU, held under a budget as the query counts hold the server.

Counted, not timed: CI draws with a software renderer, where a time says nothing about a real
GPU, while the number of shader programs and of draw calls a frame is the same everywhere.
"""

import tempfile

from django.test import override_settings

from netbox_spatial_lens.tests.base import DEVICES_READY, BrowserTestCase, budget_floor

DRAWN_3D = "document.querySelector('[data-lens-3d-controls]')?.hidden === false"

# On budget_floor (20 racks of 20 devices, half of them with images); programs count from the page load, so
# Devices includes Cabinets.
CABINETS = {'programs': 11, 'textureTexels': 10_500_000, 'lastFrameDraws': 150}
DEVICES = {'programs': 14, 'textureTexels': 14_000_000, 'lastFrameDraws': 200}


class FloorBudgetTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(tempfile.TemporaryDirectory())))
        self.floor = budget_floor(self.site, self.manufacturer, self.role)

    def assert_within(self, counts: dict[str, int], budget: dict[str, int], view: str):
        with self.subTest(view=view):
            over = {key: counts[key] for key, limit in budget.items() if counts[key] > limit}
            self.assertEqual(over, {}, f'{view}: {counts} against the budget {budget}')

    def redraw(self, page):
        # The stage draws on demand: a small turn makes it draw a frame with everything in it.
        page.evaluate("""() => {
          const canvas = [...document.querySelectorAll('[data-lens-3d-canvas] canvas, .lens-3d canvas')]
            .find((node) => node.getBoundingClientRect().width > 300);
          const box = canvas.getBoundingClientRect();
          canvas.dispatchEvent(new WheelEvent('wheel', {
            deltaY: 4, bubbles: true, cancelable: true, clientX: box.x + box.width / 2, clientY: box.y + box.height / 2,
          }));
        }""")
        # The turn asks for a frame; the second one after it has drawn.
        page.evaluate('() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')

    def test_the_cabinets_and_the_devices_views_stay_within_budget(self):
        page = self.open(self.floor.get_absolute_url())
        self.wait_for(page, DRAWN_3D)
        self.redraw(page)
        self.assert_within(self.webgl_counts(page), CABINETS, 'Cabinets')
        page.click('[data-lens-rack-display="devices"]')
        self.wait_for(page, DEVICES_READY)
        # The devices draw before their images arrive, then again once they have.
        page.wait_for_load_state('networkidle')
        self.redraw(page)
        self.assert_within(self.webgl_counts(page), DEVICES, 'Devices')
        self.assertEqual(self.console_errors(page), [])
