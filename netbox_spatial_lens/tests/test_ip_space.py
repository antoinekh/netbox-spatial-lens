"""Where the IP space heat map puts a block: at its place in the space, at its size."""

from itertools import pairwise

import netaddr
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from ipam.models import RIR, VRF, Aggregate, IPAddress, IPRange, Prefix, Role
from utilities.testing import create_test_user

from netbox_spatial_lens.beta import BetaFeature
from netbox_spatial_lens.ip_space import (
    GLOBAL,
    GLOBAL_TABLE,
    SIDE,
    ColourBy,
    Rect,
    address_count,
    build_ip_space,
    choose_vrf,
    place,
    read_holdings,
    shortest_side,
)
from netbox_spatial_lens.palette import categorical_colour
from netbox_spatial_lens.tests.base import lens_settings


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

    def test_the_shortest_side_is_known_from_the_sizes_alone(self):
        for root in (netaddr.IPNetwork('10.0.0.0/8'), netaddr.IPNetwork('10.112.0.0/15')):
            for length in range(root.prefixlen, 31):
                for network in (
                    netaddr.IPNetwork(f'{root.network}/{length}'),
                    netaddr.IPNetwork(f'{root[-1]}/{length}').cidr,
                ):
                    rect = place(root, network)
                    self.assertEqual(shortest_side(root, network), min(rect.width, rect.height), network)


def utilised_range(start: str, end: str) -> IPRange:
    return IPRange.objects.create(
        start_address=netaddr.IPNetwork(start), end_address=netaddr.IPNetwork(end), mark_utilized=True
    )


class AddressCountTest(SimpleTestCase):
    def test_a_count_up_to_an_ipv4_space_keeps_its_digits(self):
        self.assertEqual(address_count(65_536), '65,536')
        self.assertEqual(address_count(2**32), '4,294,967,296')

    def test_a_larger_count_reads_as_a_power_of_two(self):
        self.assertEqual(address_count(2**96), '2⁹⁶')
        self.assertEqual(address_count(2**76 + 2**60), '≈ 2⁷⁶')


@lens_settings(beta_features=[BetaFeature.IPAM_HEATMAP.value])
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
        return build_ip_space(network, holdings, choose_vrf(holdings.vrf_choices(network), vrf))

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
        choices = self.holdings('192.168.0.0/16').vrf_choices(netaddr.IPNetwork('192.168.0.0/16'))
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


class UsageTest(SpaceTestCase):
    """A prefix's usage on the map is the figure NetBox shows on the prefix's own page."""

    def assert_as_netbox(self, *prefixes: Prefix, vrf: str = GLOBAL):
        drawn = {b.network: b.percent for b in self.space('192.168.0.0/16', vrf).blocks}
        for prefix in prefixes:
            prefix.refresh_from_db()
            self.assertAlmostEqual(drawn[prefix.prefix], prefix.get_utilization(), msg=str(prefix.prefix))

    def test_an_address_entered_twice_counts_once(self):
        lan = Prefix.objects.create(prefix='192.168.8.0/29')
        for host in ('192.168.8.1', '192.168.8.1', '192.168.8.2'):
            IPAddress.objects.create(address=f'{host}/29')
        self.assert_as_netbox(lan)

    def test_a_utilised_range_counts_only_when_it_lies_wholly_inside(self):
        inside = Prefix.objects.create(prefix='192.168.8.0/24')
        straddled = Prefix.objects.create(prefix='192.168.9.0/24')
        utilised_range('192.168.8.10/24', '192.168.8.19/24')
        utilised_range('192.168.9.250/24', '192.168.10.5/24')
        IPAddress.objects.create(address='192.168.8.12/24')
        IPAddress.objects.create(address='192.168.8.30/24')
        self.assert_as_netbox(inside, straddled)

    def test_a_pool_counts_every_address_and_a_full_range_fills_it(self):
        pool = Prefix.objects.create(prefix='192.168.8.0/30', is_pool=True)
        IPAddress.objects.create(address='192.168.8.0/30')
        full = Prefix.objects.create(prefix='192.168.9.0/30')
        utilised_range('192.168.9.1/30', '192.168.9.2/30')
        self.assert_as_netbox(pool, full)

    def test_an_ipv6_prefix_counts_its_own_addresses_and_not_the_ipv4_ones_of_the_same_number(self):
        lan = Prefix.objects.create(prefix=netaddr.IPNetwork('2001:db8::/120'))
        for host in ('2001:db8::1', '2001:db8::1', '2001:db8::2'):
            IPAddress.objects.create(address=netaddr.IPNetwork(f'{host}/120'))
        IPAddress.objects.create(address=netaddr.IPNetwork('0.0.0.3/8'))
        (block,) = self.space('2001:db8::/112', GLOBAL).blocks
        lan.refresh_from_db()
        self.assertAlmostEqual(block.percent, lan.get_utilization())

    def test_a_container_counts_the_prefixes_of_its_own_vrf(self):
        container = Prefix.objects.create(prefix='192.168.16.0/20', status='container')
        Prefix.objects.create(prefix='192.168.16.0/24')
        Prefix.objects.create(prefix='192.168.17.0/24', vrf=self.shared)
        self.assert_as_netbox(container)


class FreeSpaceTest(SpaceTestCase):
    def test_a_free_block_lies_wholly_inside_or_outside_an_empty_container(self):
        container = netaddr.IPNetwork('192.168.96.0/19')
        Prefix.objects.create(prefix=container, status='container')
        space = self.space('192.168.0.0/16', GLOBAL)
        for block in space.free + space.largest_free:
            self.assertTrue(
                block.network in container or not (netaddr.IPSet([block.network]) & netaddr.IPSet([container])),
                block.network,
            )
        top = [b.network for b in space.blocks + space.free if b.top]
        self.assertEqual(netaddr.IPSet(top).size, sum(network.size for network in top))

    def test_an_active_prefix_at_the_root_fills_its_map(self):
        lan = Prefix.objects.create(prefix='172.16.5.0/24')
        for host in range(1, 101):
            IPAddress.objects.create(address=f'172.16.5.{host}/24')
        space = self.space('172.16.5.0/24', GLOBAL)
        self.assertEqual(space.allocated, 256)
        self.assertEqual(space.free, [])
        (block,) = space.blocks
        self.assertTrue(block.top)
        lan.refresh_from_db()
        self.assertAlmostEqual(block.percent, lan.get_utilization())

    def test_the_lists_hold_blocks_too_small_to_draw(self):
        root = netaddr.IPNetwork('10.0.0.0/8')
        Aggregate.objects.create(prefix=root, rir=self.rir)
        link = Prefix.objects.create(prefix=netaddr.IPNetwork('10.0.0.0/30'))
        IPAddress.objects.create(address='10.0.0.1/30')
        IPAddress.objects.create(address='10.0.0.2/30')
        for cidr in (netaddr.IPSet([root]) - netaddr.IPSet(['10.0.0.0/26'])).iter_cidrs():
            if cidr != link.prefix:
                Prefix.objects.create(prefix=cidr)
        space = self.space('10.0.0.0/8', GLOBAL)
        self.assertNotIn(link.prefix, [b.network for b in space.blocks])
        self.assertEqual(space.fullest[0].network, link.prefix)
        self.assertEqual(
            [str(b.network) for b in space.largest_free], ['10.0.0.32/27', '10.0.0.16/28', '10.0.0.8/29', '10.0.0.4/30']
        )

    def test_blocks_of_one_size_are_drawn_alike_whether_tall_or_wide(self):
        Aggregate.objects.create(prefix='10.0.0.0/8', rir=self.rir)
        quarters = [Prefix.objects.create(prefix=cidr).prefix for cidr in netaddr.IPNetwork('10.0.0.0/23').subnet(25)]
        drawn = [b.network for b in self.space('10.0.0.0/8', GLOBAL).blocks]
        self.assertIn(sum(quarter in drawn for quarter in quarters), (0, len(quarters)))


class NestingTest(SpaceTestCase):
    def test_a_prefix_inside_a_prefix_is_an_outline_that_leaves_the_gauge_whole(self):
        Prefix.objects.create(prefix='192.168.2.0/24')
        blocks = {str(b.network): b for b in self.space('192.168.0.0/16', GLOBAL).blocks}
        self.assertFalse(blocks['192.168.0.0/22'].nested)
        self.assertTrue(blocks['192.168.2.0/24'].nested)
        self.assertIsNone(blocks['192.168.2.0/24'].level)


class RoleColourTest(SpaceTestCase):
    def test_the_legend_and_the_role_finder_give_a_role_one_colour(self):
        # Two roles whose names hash to one colour: one on a container only, one on a prefix.
        by_colour: dict[str, str] = {}
        for n in range(100):
            name = f'role-{n}'
            if categorical_colour(name) in by_colour:
                pair = (by_colour[categorical_colour(name)], name)
                break
            by_colour[categorical_colour(name)] = name
        on_container, on_prefix = (Role.objects.create(name=name, slug=name) for name in sorted(pair))
        Prefix.objects.create(prefix='192.168.16.0/20', status='container', role=on_container)
        Prefix.objects.create(prefix='192.168.8.0/24', role=on_prefix)
        space = build_ip_space(
            netaddr.IPNetwork('192.168.0.0/16'), self.holdings('192.168.0.0/16'), GLOBAL_TABLE, colour_by=ColourBy.ROLE
        )
        legend = {entry.key: entry.colour for entry in space.legend}
        (roles,) = [rows for group, _, rows in space.finders if group == 'iprole']
        finder = {row.key: row.colour for row in roles}
        self.assertEqual(legend[on_prefix.slug], finder[on_prefix.slug])


class LocaleTest(SpaceTestCase):
    def test_a_french_reader_gets_gauges_the_browser_can_read(self):
        Prefix.objects.create(prefix='192.168.8.0/29')
        for host in range(1, 6):
            IPAddress.objects.create(address=f'192.168.8.{host}/29')
        response = self.client.get(
            reverse('plugins:netbox_spatial_lens:ip_space'),
            {'root': '192.168.0.0/16', 'vrf': GLOBAL},
            headers={'accept-language': 'fr'},
        )
        self.assertContains(response, '--lens-fill: 83.3%')


class ThumbnailTest(SpaceTestCase):
    def test_a_card_leaves_out_what_would_be_smaller_than_a_pixel(self):
        Aggregate.objects.create(prefix='10.0.0.0/8', rir=self.rir)
        Prefix.objects.create(prefix='10.0.0.0/24')
        cards = {str(card.root): card for card in self.page().context['cards']}
        self.assertEqual(cards['10.0.0.0/8'].space.blocks, [])
        self.assertEqual([str(b.network) for b in self.space('10.0.0.0/8', GLOBAL).blocks], ['10.0.0.0/24'])


class DetailCostTest(SpaceTestCase):
    def test_a_space_reads_only_the_vrf_it_draws(self):
        IPAddress.objects.create(address='192.168.1.1/24', vrf=self.shared)
        root = netaddr.IPNetwork('192.168.0.0/16')
        holdings = read_holdings(
            [root],
            prefixes=Prefix.objects.all(),
            addresses=IPAddress.objects.all(),
            ranges=IPRange.objects.all(),
            vrf=GLOBAL_TABLE,
        )
        self.assertEqual(set(holdings.tables), {(4, None)})

    def test_more_prefixes_and_vrfs_cost_no_more_queries(self):
        def count() -> int:
            with CaptureQueriesContext(connection) as captured:
                self.page(root='192.168.0.0/16')
            return len(captured)

        self.page(root='192.168.0.0/16')
        before = count()
        for n in range(1, 4):
            vrf = VRF.objects.create(name=f'Other {n}')
            Prefix.objects.create(prefix=f'192.168.{n * 16}.0/24', vrf=vrf)
            Prefix.objects.create(prefix=f'192.168.{n * 16 + 1}.0/24', vrf=self.shared)
            IPAddress.objects.create(address=f'192.168.{n * 16 + 1}.1/24', vrf=self.shared)
        self.assertEqual(count(), before)


class Ipv6Test(SpaceTestCase):
    """An IPv6 space draws as an IPv4 one does, beside it, with no number of one family read as the other."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Aggregate.objects.create(prefix=netaddr.IPNetwork('2001:db8::/32'), rir=cls.rir)
        Prefix.objects.create(prefix=netaddr.IPNetwork('2001:db8::/48'), status='container')
        Prefix.objects.create(prefix=netaddr.IPNetwork('2001:db8:1::/48'), status='container')
        cls.lan = Prefix.objects.create(prefix=netaddr.IPNetwork('2001:db8::/64'))
        for host in range(1, 4):
            IPAddress.objects.create(address=netaddr.IPNetwork(f'2001:db8::{host}/64'))

    def test_the_space_counts_its_prefixes_and_cuts_its_free_space_at_the_containers(self):
        space = self.space('2001:db8::/32', GLOBAL)
        self.assertEqual(space.allocated, 2**64)
        self.assertEqual([str(b.network) for b in space.blocks if b.top], ['2001:db8::/48', '2001:db8:1::/48'])
        for container in (netaddr.IPNetwork('2001:db8::/48'), netaddr.IPNetwork('2001:db8:1::/48')):
            for block in space.free:
                self.assertTrue(
                    block.network in container or not (netaddr.IPSet([block.network]) & netaddr.IPSet([container])),
                    block.network,
                )
        self.assertEqual(str(space.largest_free[0].network), '2001:db8:8000::/33')

    def test_a_prefix_that_rounds_to_nothing_is_not_listed_as_full(self):
        self.assertEqual(self.space('2001:db8::/48', GLOBAL).fullest, [])

    def test_the_inner_map_counts_the_prefix_as_netbox_does(self):
        (block,) = self.space('2001:db8::/48', GLOBAL).blocks
        self.assertAlmostEqual(block.percent, Prefix.objects.get(pk=self.lan.pk).get_utilization())

    def test_the_overview_shows_both_families_and_each_page_opens(self):
        roots = [str(card.root) for card in self.page().context['cards']]
        self.assertEqual(roots, ['192.168.0.0/16', '2001:db8::/32'])
        for root in roots:
            self.assertEqual(self.page(root=root).status_code, 200)
