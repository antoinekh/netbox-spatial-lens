"""
The 2D plan driven with a pointer and the find box: the hover card, the cabling a rack lights,
and what a narrowing leaves on show, racks and the runs between them alike.
"""

from netbox_spatial_lens.tests.base import BrowserTestCase, cable, make_device, make_floor, make_rack, place

CARD = "document.querySelector('[data-lens-hover]')"


class PlanTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.floor = make_floor(self.site, width=20, depth=10)
        self.racks = {}
        for index, name in enumerate(('RA', 'RB', 'RC')):
            self.racks[name] = make_rack(self.site, name=name, asset_tag=f'TAG-{name}')
            place(self.floor, self.racks[name], x=200 + index * 400, y=300)
        near = make_device(self.site, self.racks['RA'], 'a1', self.role, self.manufacturer, interfaces=1)
        far = make_device(self.site, self.racks['RB'], 'b1', self.role, self.manufacturer, interfaces=1)
        cable(near.interfaces.first(), far.interfaces.first())

    def open_plan(self):
        page = self.open(f'{self.floor.get_absolute_url()}?runs=1#view=2d')
        self.wait_for(page, f"{CARD} !== null && document.readyState === 'complete'")
        return page

    def rack(self, name: str) -> str:
        return f'svg.lens-floor [data-rack-id="{self.racks[name].pk}"]'

    def classes(self, page, selector: str) -> list[str]:
        return page.eval_on_selector(selector, 'node => [...node.classList]')

    def test_hovering_a_rack_shows_its_card_and_lights_its_runs(self):
        page = self.open_plan()
        page.hover(self.rack('RA'))
        self.wait_for(page, f'{CARD}.hidden === false')
        self.assertEqual(page.eval_on_selector('[data-lens-hover] .lens-card__head', 'node => node.textContent'), 'RA')
        self.assertEqual(
            page.eval_on_selector('[data-lens-hover] .lens-card__action', 'node => node.textContent'),
            'Click to look inside',
        )
        self.assertIn('is-lit', self.classes(page, '.lens-floor-run'))

        page.hover(self.rack('RC'))
        self.wait_for(page, f"{CARD}.querySelector('.lens-card__head').textContent === 'RC'")
        self.assertNotIn('is-lit', self.classes(page, '.lens-floor-run'))
        page.mouse.move(1, 1)
        self.wait_for(page, f'{CARD}.hidden === true')
        self.assertEqual(self.console_errors(page), [])

    def test_finding_a_rack_by_its_asset_tag_recedes_the_others_and_their_runs(self):
        page = self.open_plan()
        page.fill('[data-lens-find]', 'tag-ra')
        self.wait_for(page, f"document.querySelector('{self.rack('RB')}').classList.contains('is-searched-out')")
        self.assertNotIn('is-searched-out', self.classes(page, self.rack('RA')))
        self.assertIn('is-searched-out', self.classes(page, self.rack('RC')))
        # The run joins RA, which is on show, to RB, which is not.
        self.assertIn('is-receded', self.classes(page, '.lens-floor-run'))
        self.assertEqual(page.eval_on_selector('[data-lens-rack-count]', 'node => node.textContent'), '1 of 3')

        page.fill('[data-lens-find]', 'r')
        self.wait_for(page, "!document.querySelector('.lens-floor-run').classList.contains('is-receded')")
        self.assertEqual(page.eval_on_selector('[data-lens-rack-count]', 'node => node.textContent'), '3')

        page.fill('[data-lens-find]', 'nothing like it')
        self.wait_for(page, "document.querySelector('.lens-find').classList.contains('is-empty')")
        self.assertEqual(self.console_errors(page), [])
