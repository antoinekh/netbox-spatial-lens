"""Where the IP space heat map puts a block: at its place in the space, at its size."""

from itertools import pairwise

import netaddr
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from ipam.models import RIR, VRF, Aggregate, IPAddress, IPRange, Prefix
from utilities.testing import create_test_user

from netbox_spatial_lens.ip_space import (
    GLOBAL,
    SIDE,
    ColourBy,
    Rect,
    build_ip_space,
    choose_vrf,
    place,
    read_holdings,
    vrf_choices,
)


class PlaceTest(SimpleTestCase):
    def test_the_root_fills_the_map(self):
        root = netaddr.IPNetwork('10.0.0.0/8')
        self.assertEqual(place(root, root), Rect(0, 0, SIDE, SIDE))

    def test_an_odd_root_is_two_squares_wide(self):
        root = netaddr.IPNetwork('10.112.0.0/15')
        self.assertEqual(place(root, root), Rect(0, 0, 2 * SIDE, SIDE))
        self.assertEqual(place(root, netaddr.IPNetwork('10.113.0.0/16')), Rect(SIDE, 0, SIDE, SIDE))

    def test_four_quarters_tile_the_map_without_overlap(self):
        root = netaddr.IPNetwork('10.0.0.0/8')
        quarters = [place(root, quarter) for quarter in root.subnet(10)]
        self.assertEqual({(r.width, r.height) for r in quarters}, {(SIDE / 2, SIDE / 2)})
        self.assertEqual(len({(r.x, r.y) for r in quarters}), 4)

    def test_a_half_is_a_rectangle_of_two_touching_quarters(self):
        root = netaddr.IPNetwork('10.0.0.0/8')
        half = place(root, netaddr.IPNetwork('10.0.0.0/9'))
        self.assertEqual(half.width * half.height, SIDE * SIDE / 2)
        self.assertEqual(max(half.width, half.height), SIDE)

    def test_neighbouring_blocks_touch(self):
        root = netaddr.IPNetwork('10.0.0.0/16')
        blocks = [place(root, block) for block in root.subnet(24)]
        for before, after in pairwise(blocks):
            gap = abs(before.x - after.x) + abs(before.y - after.y)
            self.assertAlmostEqual(gap, before.width)


class SpaceTestCase(TestCase):
    """Two VRFs that use the same addresses, as two routing tables may, under one aggregate."""

    @classmethod
    def setUpTestData(cls):
        cls.rir = RIR.objects.create(name='Private', slug='private', is_private=True)
        cls.aggregate = Aggregate.objects.create(prefix='192.168.0.0/16', rir=cls.rir)
        cls.shared = VRF.objects.create(name='Shared')
        cls.wide = Prefix.objects.create(prefix='192.168.0.0/20', vrf=cls.shared, status='container')
        cls.inner = Prefix.objects.create(prefix='192.168.1.0/24', vrf=cls.shared)
        cls.narrow = Prefix.objects.create(prefix='192.168.0.0/22')

    def setUp(self):
        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)

    def holdings(self, root: str):
        return read_holdings(
            [netaddr.IPNetwork(root)],
            prefixes=Prefix.objects.all(),
            addresses=IPAddress.objects.all(),
            ranges=IPRange.objects.all(),
        )

    def space(self, root: str, vrf: str):
        network = netaddr.IPNetwork(root)
        holdings = self.holdings(root)
        return build_ip_space(network, holdings, choose_vrf(vrf_choices(network, holdings), vrf))

    def page(self, **query):
        return self.client.get(reverse('plugins:netbox_spatial_lens:ip_space'), query)


class OneVrfTest(SpaceTestCase):
    def test_a_map_draws_the_prefixes_of_one_vrf(self):
        shared = self.space('192.168.0.0/16', str(self.shared.pk))
        self.assertEqual([str(b.network) for b in shared.blocks], ['192.168.0.0/20', '192.168.1.0/24'])
        global_ = self.space('192.168.0.0/16', GLOBAL)
        self.assertEqual([str(b.network) for b in global_.blocks], ['192.168.0.0/22'])

    def test_no_two_blocks_a_reader_points_at_overlap(self):
        for vrf in (str(self.shared.pk), GLOBAL):
            space = self.space('192.168.0.0/16', vrf)
            top = [b.network for b in space.blocks + space.free if b.top]
            self.assertEqual(netaddr.IPSet(top).size, sum(network.size for network in top), vrf)

    def test_the_vrf_offered_first_holds_the_most_prefixes(self):
        choices = vrf_choices(netaddr.IPNetwork('192.168.0.0/16'), self.holdings('192.168.0.0/16'))
        self.assertEqual(
            [(c.key, c.label, c.count) for c in choices], [(str(self.shared.pk), 'Shared', 2), (GLOBAL, 'Global', 1)]
        )

    def test_the_page_opens_a_space_on_its_first_vrf_and_lists_the_others(self):
        response = self.page(root='192.168.0.0/16')
        self.assertEqual(response.context['vrf'].key, str(self.shared.pk))
        self.assertContains(response, 'data-name="192.168.0.0/20"')
        self.assertNotContains(response, 'data-name="192.168.0.0/22"')
        self.assertContains(response, '?root=192.168.0.0%2F16&amp;vrf=global')

    def test_the_vrf_asked_for_is_drawn(self):
        response = self.page(root='192.168.0.0/16', vrf=GLOBAL)
        self.assertEqual(response.context['vrf'].key, GLOBAL)
        self.assertContains(response, 'data-name="192.168.0.0/22"')
        self.assertNotContains(response, 'data-name="192.168.0.0/20"')

    def test_a_container_opens_in_the_vrf_of_the_map(self):
        response = self.page(root='192.168.0.0/16', vrf=str(self.shared.pk))
        self.assertContains(response, f'?root=192.168.0.0%2F20&amp;vrf={self.shared.pk}')

    def test_the_prefixes_are_not_coloured_by_vrf(self):
        self.assertNotIn('vrf', [option.value for option in ColourBy])


class OverviewTest(SpaceTestCase):
    def test_with_no_space_asked_for_every_space_is_a_card(self):
        Aggregate.objects.create(prefix='10.0.0.0/8', rir=self.rir)
        response = self.page()
        self.assertIsNone(response.context['space'])
        self.assertEqual([str(card.root) for card in response.context['cards']], ['10.0.0.0/8', '192.168.0.0/16'])
        self.assertContains(response, 'href="?root=10.0.0.0%2F8"')
        self.assertContains(response, 'href="?root=192.168.0.0%2F16"')

    def test_a_card_draws_its_space_in_the_vrf_it_opens_on(self):
        (card,) = self.page().context['cards']
        self.assertEqual(card.vrf.key, str(self.shared.pk))
        self.assertEqual([str(b.network) for b in card.space.blocks if b.top], ['192.168.0.0/20'])

    def test_more_spaces_cost_no_more_queries(self):
        def count() -> int:
            with CaptureQueriesContext(connection) as captured:
                self.page()
            return len(captured)

        self.page()
        before = count()
        for second in range(1, 4):
            Aggregate.objects.create(prefix=f'10.{second}.0.0/16', rir=self.rir)
            Prefix.objects.create(prefix=f'10.{second}.0.0/24')
        self.assertEqual(count(), before)
