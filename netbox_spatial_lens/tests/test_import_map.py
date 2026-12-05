"""
The import map a page hands the browser: every module of the plugin, at a URL that changes with
the file, and every name a module imports resolved by it.

A module imported by a name the map does not carry fails to load, and one mapped to a URL that
does not change with the file is served stale after an upgrade, mixed with fresh ones.
"""

import json
import re
from pathlib import Path

from django.urls import reverse

import netbox_spatial_lens
from netbox_spatial_lens.tests.base import LensTestCase, make_floor, make_rack, place

SCRIPTS = Path(netbox_spatial_lens.__file__).parent / 'static' / 'netbox_spatial_lens'
# JSDoc blocks hold type imports, which only the type checker resolves.
JSDOC = re.compile(r'/\*\*.*?\*/', re.S)
BARE_IMPORT = re.compile(r"""(?:^import\s[^;]*?\sfrom\s*|\bimport\(\s*)'([^.'/][^']*)'""", re.M)


class ImportMapTest(LensTestCase):
    def setUp(self):
        from utilities.testing import create_test_user

        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)
        self.floor = make_floor(self.site)
        self.rack = make_rack(self.site)
        place(self.floor, self.rack)

    def import_map(self, url: str) -> dict[str, str]:
        html = self.client.get(url).content.decode()
        match = re.search(r'<script type="importmap">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match, f'{url} has no import map')
        return json.loads(match.group(1))['imports']

    def pages(self) -> list[str]:
        return [
            self.floor.get_absolute_url(),
            reverse('dcim:rack_lens', args=[self.rack.pk]),
            reverse('plugins:netbox_spatial_lens:world'),
            reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]),
            reverse('plugins:netbox_spatial_lens:floorlayer_add'),
        ]

    def test_every_page_with_a_script_maps_every_module_at_a_versioned_url(self):
        modules = {f'lens/{path.stem}' for path in SCRIPTS.glob('*.js')}
        for url in self.pages():
            with self.subTest(url=url):
                imports = self.import_map(url)
                self.assertEqual(modules - imports.keys(), set())
                for name in modules:
                    self.assertIn('?v=', imports[name], name)

    def test_every_name_a_module_imports_is_mapped(self):
        imports = self.import_map(self.floor.get_absolute_url())
        for path in SCRIPTS.glob('*.js'):
            for name in BARE_IMPORT.findall(JSDOC.sub('', path.read_text())):
                with self.subTest(module=path.name, name=name):
                    self.assertTrue(name in imports or any(name.startswith(p) for p in imports if p.endswith('/')))
