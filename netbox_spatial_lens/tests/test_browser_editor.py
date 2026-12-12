"""
The layout editor, driven with a pointer as a reader drives it, down to what Save writes.
"""

from dcim.models import Location
from django.urls import reverse

from netbox_spatial_lens.models import LocationPlacement, RackPlacement
from netbox_spatial_lens.tests.base import BrowserTestCase, make_floor, make_rack, place, rectangle_outline


class EditorTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.floor = make_floor(self.site, width=10, depth=8)
        self.placed = make_rack(self.site, name='Placed')
        self.loose = make_rack(self.site, name='Loose')
        self.before = place(self.floor, self.placed, x=200, y=200)

    def centre_of(self, page, selector: str) -> tuple[float, float]:
        box = page.locator(selector).bounding_box()
        return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2

    def test_place_turn_move_undo_and_save(self):
        page = self.open(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.wait_for(page, "document.querySelector('[data-lens-save]') !== null && document.readyState === 'complete'")

        # Put the loose rack down in the middle of the plan, then turn it.
        page.click(f'[data-lens-unplaced] [data-lens-rack="{self.loose.pk}"]')
        x, y = self.centre_of(page, 'svg.lens-floor')
        page.mouse.click(x, y)
        self.wait_for(page, f'document.querySelector(\'.lens-rack[data-rack-id="{self.loose.pk}"]\') !== null')
        page.click('[data-lens-rotate="90"]')

        # Drag the placed rack, then take the drag back.
        x, y = self.centre_of(page, f'.lens-rack[data-rack-id="{self.placed.pk}"]')
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 80, y + 40, steps=8)
        page.mouse.up()
        page.click('[data-lens-undo]')

        page.click('[data-lens-save]')
        self.wait_for(page, "document.querySelector('[data-lens-status]').textContent.trim() === 'Saved'")
        self.assertEqual(self.console_errors(page), [])

        new = RackPlacement.objects.get(rack=self.loose)
        self.assertEqual(new.floor, self.floor)
        self.assertEqual(float(new.rotation), 90.0)
        self.before.refresh_from_db()
        self.assertEqual((float(self.before.x), float(self.before.y)), (200.0, 200.0))

    def test_a_refused_area_says_why_on_the_status_line(self):
        plan = make_floor(self.site, name='Site plan', width=10, depth=8)
        building = Location.objects.create(site=self.site, name='Tower', slug='tower')
        drawn = rectangle_outline(200, 200, 400, 300)
        LocationPlacement.objects.create(floor=plan, location=building, points=drawn)
        page = self.open(reverse('plugins:netbox_spatial_lens:floor_layout', args=[plan.pk]))
        self.wait_for(page, "document.querySelector('[data-lens-save]') !== null && document.readyState === 'complete'")

        # Select the area, then drag its first corner past the far side, so the outline crosses itself.
        x, y = self.centre_of(page, '.lens-area-body')
        page.mouse.click(x, y)
        self.wait_for(page, 'document.querySelector(\'.lens-area-handle[data-corner="0"]\') !== null')
        x, y = self.centre_of(page, '.lens-area-handle[data-corner="0"]')
        box = page.locator('.lens-area-body').bounding_box()
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(box['x'] + box['width'] * 1.2, box['y'] + box['height'] / 2, steps=8)
        page.mouse.up()

        page.click('[data-lens-save]')
        self.wait_for(page, "document.querySelector('[data-lens-status]').textContent.includes('crosses itself')")
        self.assertIn('Tower', page.text_content('[data-lens-status]'))
        self.assertEqual(LocationPlacement.objects.get(location=building).points, drawn)

    def test_the_panel_says_every_rack_is_placed_only_while_it_is_empty(self):
        page = self.open(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.wait_for(page, "document.querySelector('[data-lens-save]') !== null && document.readyState === 'complete'")
        note = page.get_by_text('Every rack at this site is placed.')
        loose = f'[data-lens-unplaced] [data-lens-rack="{self.loose.pk}"]'
        self.assertFalse(note.is_visible())

        page.click(loose)
        x, y = self.centre_of(page, 'svg.lens-floor')
        page.mouse.click(x, y)
        self.wait_for(page, f"document.querySelector('{loose}') === null")
        self.assertTrue(note.is_visible())

        page.click('[data-lens-undo]')
        self.wait_for(page, f"document.querySelector('{loose}') !== null")
        self.assertFalse(note.is_visible())
        self.assertEqual(self.console_errors(page), [])

    def test_a_zoom_leaves_the_address_alone(self):
        # The editor's hash is the layer form's request, and a written zoom would sit beside it.
        page = self.open(reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]))
        self.wait_for(page, "document.querySelector('[data-lens-save]') !== null && document.readyState === 'complete'")
        page.click('[data-lens-zoom="in"]')
        # The zoom writes the address, where it keeps it, in the same call that marks the plan zoomed.
        self.wait_for(page, "document.querySelector('svg.lens-floor').classList.contains('is-zoomed')")
        self.assertEqual(page.evaluate('window.location.hash'), '')
        self.assertEqual(self.console_errors(page), [])
