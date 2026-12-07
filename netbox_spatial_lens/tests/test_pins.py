"""
The npm copies the checks read are the releases the plugin loads by default.

The browser tests serve Three.js and MapLibre from `node_modules` in place of their CDN, and the
type checker reads their types from there, so a copy at another release tests and types code the
plugin never runs.
"""

import json
import re
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase
from netbox.plugins import get_plugin_config

LOCK = Path(__file__).resolve().parents[2] / 'package-lock.json'


def locked(package: str) -> str:
    return json.loads(LOCK.read_text())['packages'][f'node_modules/{package}']['version']


def default_release(setting: str, pattern: str) -> str:
    match = re.search(pattern, get_plugin_config('netbox_spatial_lens', setting))
    if match is None:
        raise AssertionError(f'{setting} names no release')
    return match.group(1)


@skipUnless(LOCK.exists(), 'package-lock.json sits in a checkout, not in an installed package')
class PinsTest(SimpleTestCase):
    def test_three_and_its_types_are_the_release_three_base_loads(self):
        release = default_release('three_base', r'/three@([\d.]+)/')
        self.assertEqual(locked('three'), release)
        self.assertEqual(locked('@types/three'), release)

    def test_maplibre_is_the_release_map_js_and_map_css_load(self):
        self.assertEqual(locked('maplibre-gl'), default_release('map_js', r'/maplibre-gl/([\d.]+)/'))
        self.assertEqual(locked('maplibre-gl'), default_release('map_css', r'/maplibre-gl/([\d.]+)/'))
