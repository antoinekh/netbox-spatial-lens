"""Where the IP space heat map puts a block: at its place in the space, at its size."""

from itertools import pairwise

import netaddr
from django.test import SimpleTestCase

from netbox_spatial_lens.ip_space import SIDE, Rect, place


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
