"""
What the reader has narrowed a drawing to survives what it should: a link, a colouring switch, a
reload, the way back, a new tab. Only a running script keeps it, so only a browser can test it.
"""

import netaddr
from django.urls import reverse
from ipam.models import VRF, Prefix, Role

from netbox_spatial_lens.beta import BetaFeature
from netbox_spatial_lens.tests.base import (
    BrowserTestCase,
    cable,
    lens_settings,
    make_device,
    make_floor,
    make_rack,
    place,
)

IP_DRAWN = "document.querySelector('[data-chars]')?.style.getPropertyValue('--lens-ip-scale') > ''"
DRAWN_3D = "document.querySelector('[data-lens-3d-controls]')?.hidden === false"

# The state the rack page shows, read from its controls rather than from the hash.
READ_RACK = """() => {
  const all = (selector) => [...document.querySelectorAll(selector)];
  return {
    mode: all('[data-lens-mode][aria-pressed=true]').map((b) => b.dataset.lensMode).join(),
    names: document.querySelector('[data-lens-labels]').getAttribute('aria-pressed'),
    view: all('[data-lens-view].active').map((b) => b.dataset.lensView).join() || 'hand',
    bands: all('[data-lens-band][aria-pressed=true]')
      .map((b) => `${b.closest('ul').dataset.lensFilter}:${b.dataset.lensBand}`),
    picks: all('[data-lens-pick][aria-checked=true]').map((row) => row.dataset.lensPick),
    find: document.querySelector('[data-lens-find]').value,
  };
}"""
DEVICE_NAMES = (
    "[...document.querySelectorAll('.lens-3d__labels .lens-3d__name')].filter((n) => n.style.display !== 'none').length"
)
WHEEL = """(selector) => {
  const target = [...document.querySelectorAll(selector)].find((node) => node.getBoundingClientRect().width > 300);
  const box = target.getBoundingClientRect();
  target.dispatchEvent(new WheelEvent('wheel', {
    deltaY: -120, ctrlKey: selector.startsWith('svg'), bubbles: true, cancelable: true,
    clientX: box.x + box.width / 3, clientY: box.y + box.height / 3,
  }));
}"""


class RackStateTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.rack = make_rack(self.site, name='R1', u_height=12)
        a = make_device(
            self.site, self.rack, 'a', self.role, self.manufacturer, position=1, interfaces=1, power_ports=1
        )
        b = make_device(self.site, self.rack, 'b', self.role, self.manufacturer, position=3, interfaces=1)
        pdu = make_device(
            self.site, self.rack, 'pdu', self.switch_role, self.manufacturer, position=5, power_ports=1, outlets=1
        )
        cable(a.interfaces.first(), b.interfaces.first())
        cable(a.powerports.first(), pdu.poweroutlets.first())
        self.url = reverse('dcim:rack_lens', args=[self.rack.pk])

    def open_rack(self, query: str = '?colour=role', hash_: str = ''):
        page = self.open(f'{self.url}{query}{hash_}')
        self.wait_for(page, DRAWN_3D)
        return page

    def test_a_link_opens_the_rack_as_it_says(self):
        # Three devices face the front: their names show from the front and the 3/4 view, on either face.
        for mode in ('images', 'colour'):
            for names in ('on', 'off'):
                for view in ('front', 'rear', 'side', 'angle'):
                    with self.subTest(mode=mode, names=names, view=view):
                        page = self.open_rack(hash_=f'#mode={mode}&names={names}&camera={view}')
                        shown = 3 if names == 'on' and view in ('front', 'angle') else 0
                        self.wait_for(page, f'{DEVICE_NAMES} === {shown}')
                        state = page.evaluate(READ_RACK)
                        self.assertEqual(
                            (state['mode'], state['names'], state['view']), (mode, str(names == 'on').lower(), view)
                        )
                        self.assertEqual(self.console_errors(page), [])
                        page.context.close()

    def test_another_colouring_keeps_the_view_and_the_filters_but_not_the_device_bands(self):
        page = self.open_rack()
        page.click('ul[data-lens-filter="devices"] [data-lens-band]')
        page.click('[data-lens-labels]')
        page.click('[data-lens-view="rear"]')
        page.click('ul[data-lens-filter="cables"] [data-lens-band]')
        page.evaluate("document.querySelector('[data-lens-pick]').click()")
        page.fill('[data-lens-find]', 'a')
        before = page.evaluate(READ_RACK)
        # A band read off the old colouring must not travel, since another colouring may share its key.
        carried = page.eval_on_selector('a[data-lens-keep-state][href*="colour=status"]', '(link) => link.hash')
        self.assertNotIn('band-devices', carried)
        self.assertIn('band-cables', carried)
        page.click('a[data-lens-keep-state][href*="colour=status"]')
        self.wait_for(page, DRAWN_3D)
        after = page.evaluate(READ_RACK)
        for key in ('mode', 'names', 'view', 'picks', 'find'):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(before['mode'], 'colour')
        self.assertEqual([band for band in after['bands'] if band.startswith('devices:')], [])
        self.assertEqual(
            [band for band in after['bands'] if band.startswith('cables:')],
            [band for band in before['bands'] if band.startswith('cables:')],
        )
        self.assertEqual(self.console_errors(page), [])

    def test_a_link_carries_the_state_before_anybody_clicks_it(self):
        page = self.open_rack()
        page.click('[data-lens-mode="colour"]')
        href = page.get_attribute('a[data-lens-keep-state][href*="colour=status"]', 'href')
        hash_ = page.evaluate('document.querySelector(\'a[data-lens-keep-state][href*="colour=status"]\').hash')
        self.assertIn('colour=status', href)
        self.assertIn('mode=colour', hash_)

    def test_a_reload_right_after_typing_keeps_the_find_box(self):
        page = self.open_rack()
        page.fill('[data-lens-find]', 'pdu')
        page.reload()
        self.wait_for(page, DRAWN_3D)
        self.assertEqual(page.evaluate(READ_RACK)['find'], 'pdu')

    def test_the_way_back_opens_the_last_camera_of_a_burst(self):
        page = self.open_rack()
        # Turns closer together than the address waits between writes, so the last one is left to the way out.
        for _ in range(3):
            page.evaluate(WHEEL, '[data-lens-3d-canvas] canvas')
            page.wait_for_timeout(30)
        last = page.evaluate("document.querySelector('a[data-lens-keep-state]').hash")
        page.goto(f'{self.base_url}{reverse("dcim:site_list")}')
        page.go_back()
        self.wait_for(page, DRAWN_3D)
        camera = [part for part in last.lstrip('#').split('&') if part.startswith('camera=')]
        self.assertTrue(camera)
        self.assertIn(camera[0], page.evaluate('location.hash'))


class FloorStateTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.floor = make_floor(self.site)
        for index, name in enumerate(('R1', 'R2', 'R3')):
            rack = make_rack(self.site, name=name, u_height=12)
            place(self.floor, rack, x=150 + 200 * index, y=200)
            make_device(self.site, rack, f'd{index}', self.role, self.manufacturer, position=1, u_height=2)

    def test_the_3d_camera_survives_another_colouring(self):
        page = self.open(f'{self.floor.get_absolute_url()}?colour=space')
        self.wait_for(page, DRAWN_3D)
        page.evaluate(WHEEL, '[data-lens-3d-canvas] canvas')
        link = 'a[data-lens-keep-state][href*="colour=role"]'
        # The controls glide on after the wheel; the link is read once they have come to rest.
        camera = self.wait_until_still(
            page, f"decodeURIComponent(document.querySelector('{link}').hash).match(/camera=[^&]+/)?.[0]"
        )
        self.assertNotEqual(camera, 'camera=angle')
        page.click(link)
        self.wait_for(page, DRAWN_3D)
        self.assertIn(camera, page.evaluate('decodeURIComponent(location.hash)'))
        self.assertEqual(page.evaluate("[...document.querySelectorAll('[data-lens-view].active')].length"), 0)
        self.assertEqual(self.console_errors(page), [])

    def test_the_2d_zoom_survives_another_colouring(self):
        page = self.open(f'{self.floor.get_absolute_url()}?colour=space#view=2d')
        self.wait_for(page, 'document.querySelector(\'[data-lens-floor-panel="2d"]\')?.hidden === false')
        page.evaluate(WHEEL, 'svg[data-lens-zoomable]')
        self.wait_for(page, "location.hash.includes('zoom=')")
        zoom = page.evaluate('decodeURIComponent(location.hash).match(/zoom=[^&]+/)[0]')
        page.click('a[data-lens-keep-state][href*="colour=role"]')
        self.wait_for(page, 'document.querySelector(\'[data-lens-floor-panel="2d"]\')?.hidden === false')
        x, y, width = (round(float(v)) for v in zoom.removeprefix('zoom=').split(','))
        box = page.evaluate("document.querySelector('svg[data-lens-zoomable]').getAttribute('viewBox')").split()
        self.assertEqual([round(float(v)) for v in box[:3]], [x, y, width])
        self.assertEqual(self.console_errors(page), [])


@lens_settings(beta_features=[BetaFeature.IPAM_HEATMAP.value])
class IpSpaceStateTest(BrowserTestCase):
    def setUp(self):
        super().setUp()
        Prefix.objects.create(prefix=netaddr.IPNetwork('10.0.0.0/16'), status='container')
        role = Role.objects.create(name='Users', slug='users')
        for third in (1, 2):
            Prefix.objects.create(prefix=netaddr.IPNetwork(f'10.0.{third}.0/24'), role=role)
        Prefix.objects.create(prefix=netaddr.IPNetwork('10.0.2.0/24'), role=role, vrf=VRF.objects.create(name='Blue'))
        self.url = f'{reverse("plugins:netbox_spatial_lens:ip_space")}?root=10.0.0.0/16'

    def searched_out(self, page) -> list[str]:
        return page.evaluate(
            "[...document.querySelectorAll('.lens-ip-block:not(.lens-ip-block--free).is-searched-out')]"
            '.map((b) => b.dataset.name)'
        )

    def test_a_reload_keeps_the_find_box_and_escape_clears_it(self):
        page = self.open(self.url)
        self.wait_for(page, IP_DRAWN)
        page.fill('[data-lens-find]', '10.0.2.')
        self.assertEqual(self.searched_out(page), ['10.0.1.0/24'])
        page.reload()
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(page.input_value('[data-lens-find]'), '10.0.2.')
        self.assertEqual(self.searched_out(page), ['10.0.1.0/24'])
        page.click('.lens-ip-map', position={'x': 5, 'y': 5})
        page.keyboard.press('Escape')
        self.assertEqual(page.input_value('[data-lens-find]'), '')
        self.assertEqual(self.searched_out(page), [])

    def click_the_match(self, page, inside: str):
        """Narrow the map to the /24 at 10.0.2.0, click it, and give the address that opens."""
        self.wait_for(page, IP_DRAWN)
        page.fill('[data-lens-find]', '10.0.2.')
        self.assertIn(inside, self.searched_out(page))
        spot = page.evaluate(
            """(() => {
              const match = document.querySelector('.lens-ip-block[data-find^="10.0.2.0/24"] rect');
              const box = match.getBoundingClientRect();
              return [box.x + box.width / 2, box.y + box.height / 2];
            })()"""
        )
        before = page.url
        page.mouse.click(*spot)
        page.wait_for_url(lambda url: url.split('#')[0] != before.split('#')[0], timeout=5000)
        return page.url

    def test_a_container_narrowed_out_still_leads_to_the_match_inside_it(self):
        page = self.open(self.url.replace('/16', '/15'))
        self.assertIn('root=10.0.0.0%2F16', self.click_the_match(page, '10.0.0.0/16'))

    def test_a_prefix_narrowed_out_still_leads_to_the_match_inside_it(self):
        Prefix.objects.filter(prefix='10.0.0.0/16').update(status='active')
        page = self.open(self.url.replace('/16', '/15'))
        self.assertIn('/ipam/prefixes/', self.click_the_match(page, '10.0.0.0/16'))

    def test_the_way_into_a_container_and_back_keeps_what_the_map_is_narrowed_to(self):
        Prefix.objects.create(prefix=netaddr.IPNetwork('10.0.0.0/15'), status='container')
        page = self.open(self.url.replace('/16', '/15'))
        self.wait_for(page, IP_DRAWN)
        self.narrow(page)
        self.click_the_match(page, '10.0.0.0/16')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.narrowing(page), [['under-50'], ['users'], '10.0.2.'])
        page.click('.lens-levels a[data-lens-keep-state]')
        page.wait_for_url('**root=10.0.0.0%2F15**')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.narrowing(page), [['under-50'], ['users'], '10.0.2.'])
        self.assertEqual(self.console_errors(page), [])

    def test_a_search_that_found_the_container_is_done_once_inside_it(self):
        Prefix.objects.filter(prefix='10.0.0.0/16').update(description='Branches')
        # Typed there, then carried by the address of a page loaded again.
        for hash_, typed in (('', 'branches'), ('#find=branches', '')):
            page = self.open(self.url.replace('/16', '/15') + hash_)
            self.wait_for(page, IP_DRAWN)
            if typed:
                page.fill('[data-lens-find]', typed)
            page.click('.lens-ip-block--container rect', position={'x': 5, 'y': 5})
            page.wait_for_url('**root=10.0.0.0%2F16**')
            self.wait_for(page, IP_DRAWN)
            self.assertEqual(page.input_value('[data-lens-find]'), '')
            self.assertEqual(self.searched_out(page), [])

    def test_a_reload_keeps_a_search_that_only_the_container_around_the_map_answers(self):
        Prefix.objects.filter(prefix='10.0.0.0/16').update(description='Branches')
        page = self.open(self.url)
        self.wait_for(page, IP_DRAWN)
        page.fill('[data-lens-find]', 'branches')
        page.reload()
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(page.input_value('[data-lens-find]'), 'branches')
        self.assertEqual(self.searched_out(page), ['10.0.1.0/24', '10.0.2.0/24'])

    def test_a_tick_carried_into_an_empty_container_does_not_come_back(self):
        Prefix.objects.create(prefix=netaddr.IPNetwork('10.0.128.0/17'), status='container')
        page = self.open(f'{self.url.replace("10.0.0.0/16", "10.0.128.0/17")}#pick-iprole=users&pick-ipstatus=active')
        self.wait_for(page, "document.querySelector('.lens-levels a[data-lens-keep-state]') !== null")
        page.keyboard.press('Escape')
        page.click('.lens-levels a[data-lens-keep-state]')
        page.wait_for_url('**root=10.0.0.0%2F16**')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.narrowing(page), [[], [], ''])

    def test_a_search_that_finds_nothing_says_so(self):
        page = self.open(f'{self.url}#find=nowhere')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(page.input_value('[data-lens-find]'), 'nowhere')
        self.assertEqual(page.locator('.lens-find.is-empty').count(), 1)

    def test_a_tick_for_a_role_the_map_has_none_of_leaves_the_address(self):
        page = self.open(f'{self.url}#pick-iprole=printers')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.searched_out(page), [])
        self.assertEqual(page.evaluate('location.hash'), '')

    def test_a_label_stays_in_its_block_before_its_font_is_in_the_cache(self):
        for cidr in ('10.0.4.0/23', '10.0.8.0/22', '10.0.16.0/21', '10.0.32.0/20', '10.0.64.0/19', '10.0.128.0/18'):
            Prefix.objects.create(prefix=netaddr.IPNetwork(cidr))
        page = self.open(self.url)
        for width in range(900, 1700, 100):
            page.set_viewport_size({'width': width, 'height': 1100})
            self.wait_for(page, f"{IP_DRAWN} && document.fonts.status === 'loaded'")
            page.evaluate('new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))')
            spilling = page.evaluate(
                """[...document.querySelectorAll('[data-chars]:not(.is-unlabelled)')].filter((block) => {
                  const right = (part) => block.querySelector(part).getBoundingClientRect().right;
                  return right('text') > right('rect');
                }).map((block) => block.dataset.name)"""
            )
            self.assertEqual(spilling, [], f'at {width} px')

    def test_a_band_and_a_tick_dim_a_block_alike(self):
        page = self.open(self.url)
        self.wait_for(page, IP_DRAWN)
        page.click('[data-lens-filter="prefixes"] [data-lens-band="under-50"]')
        opacity = page.evaluate(
            "[...document.querySelectorAll('.lens-ip-block.is-filtered')].map((b) => getComputedStyle(b).opacity)"
        )
        self.assertEqual(set(opacity), {'1'})

    def open_narrowed(self):
        page = self.open(self.url)
        self.wait_for(page, IP_DRAWN)
        self.narrow(page)
        return page

    def narrow(self, page) -> None:
        """Pick a band, tick a role and type a term."""
        page.click('[data-lens-filter="prefixes"] [data-lens-band="under-50"]')
        page.click('[data-lens-finder="iprole"] [data-lens-finder-toggle]')
        page.click('[data-lens-finder="iprole"] [data-lens-pick="users"]')
        page.fill('[data-lens-find]', '10.0.2.')
        self.assertEqual(self.narrowing(page), [['under-50'], ['users'], '10.0.2.'])

    def narrowing(self, page) -> list:
        return page.evaluate(
            """[
              [...document.querySelectorAll('[data-lens-band].is-picked')].map((b) => b.dataset.lensBand),
              [...document.querySelectorAll('[data-lens-pick][aria-checked=true]')].map((r) => r.dataset.lensPick),
              document.querySelector('[data-lens-find]').value,
            ]"""
        )

    def test_another_colouring_keeps_the_find_box_and_the_ticks(self):
        page = self.open_narrowed()
        page.click('a[data-lens-keep-state][href*="colour=status"]')
        page.wait_for_url('**colour=status**')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.narrowing(page), [[], ['users'], '10.0.2.'])
        self.assertEqual(self.console_errors(page), [])

    def test_another_vrf_keeps_everything(self):
        page = self.open_narrowed()
        page.click('.lens-toolbar .dropdown-toggle')
        page.click('.lens-toolbar a.dropdown-item:not(.active)')
        page.wait_for_url('**vrf=*')
        self.wait_for(page, IP_DRAWN)
        self.assertEqual(self.narrowing(page), [['under-50'], ['users'], '10.0.2.'])
