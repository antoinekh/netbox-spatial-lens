"""
The scripts a page hands the browser: the import map, a preload of every module its entry
imports, and the entry.

A module imported by a name the map does not carry fails to load, and one mapped to a URL that
does not change with the file is served stale after an upgrade, mixed with fresh ones. A module
not preloaded is only requested once the module importing it has arrived, one round trip later.
"""

import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

import netbox_spatial_lens
from netbox_spatial_lens.templatetags.lens import _graph, lens_scripts
from netbox_spatial_lens.tests.base import LensTestCase, make_floor, make_rack, place

PACKAGE = Path(netbox_spatial_lens.__file__).parent
SCRIPTS = PACKAGE / 'static' / 'netbox_spatial_lens'


def module_graph() -> dict[str, list[str]]:
    """What `make js-modules` read from each module with V8's parser, which CI keeps current."""
    return json.loads((PACKAGE / 'modules.json').read_text())


def reachable(entry: str) -> set[str]:
    """Every module `entry` imports, directly or not, before it runs."""
    graph = module_graph()
    found, todo = set(), [entry]
    while todo:
        for name in graph[todo.pop()]:
            if name not in found:
                found.add(name)
                todo.append(name)
    return found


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

    def pages(self) -> dict[str, str]:
        """Each page with a script, and its entry module."""
        return {
            self.floor.get_absolute_url(): 'floor',
            reverse('dcim:rack_lens', args=[self.rack.pk]): 'rack',
            reverse('plugins:netbox_spatial_lens:world'): 'world',
            reverse('plugins:netbox_spatial_lens:floor_layout', args=[self.floor.pk]): 'editor',
            reverse('plugins:netbox_spatial_lens:floorlayer_add'): 'layer_upload',
        }

    def test_every_page_with_a_script_maps_every_module_at_a_versioned_url(self):
        modules = {f'lens/{path.stem}' for path in SCRIPTS.glob('*.js')}
        for url in self.pages():
            with self.subTest(url=url):
                imports = self.import_map(url)
                self.assertEqual(modules - imports.keys(), set())
                for name in modules:
                    self.assertIn('?v=', imports[name], name)

    def test_the_head_preloads_every_module_the_entry_imports_then_loads_the_entry(self):
        for url, entry in self.pages().items():
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                head = html[: html.index('</head>')]
                imports = self.import_map(url)
                preloaded = re.findall(r'<link rel="modulepreload" href="([^"]+)">', head)
                self.assertEqual(sorted(preloaded), sorted(imports[f'lens/{name}'] for name in reachable(entry)))
                self.assertEqual(
                    re.findall(r'<script type="module" src="([^"]+)"></script>', html), [imports[f'lens/{entry}']]
                )
                self.assertIn(f'<script type="module" src="{imports[f"lens/{entry}"]}">', head)

    def test_every_page_with_a_script_asks_turbo_for_a_full_page_load(self):
        # A module runs once per document, so a page Turbo swaps in would never start its entry again.
        for url in self.pages():
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                self.assertIn('<meta name="turbo-visit-control" content="reload">', html[: html.index('</head>')])


class ModuleGraphTest(SimpleTestCase):
    def test_a_written_graph_is_read_again(self):
        with tempfile.TemporaryDirectory() as folder:
            graph = Path(folder) / 'modules.json'
            graph.write_text('{"entry": ["core"]}')
            self.assertEqual(_graph(graph, graph.stat().st_mtime_ns), {'entry': ('core',)})
            graph.write_text('{"entry": ["core", "state"]}')
            os.utime(graph, ns=(graph.stat().st_atime_ns, graph.stat().st_mtime_ns + 1_000_000_000))
            self.assertEqual(_graph(graph, graph.stat().st_mtime_ns), {'entry': ('core', 'state')})

    def test_a_module_the_graph_names_but_no_file_holds_is_not_preloaded(self):
        with tempfile.TemporaryDirectory() as folder:
            graph = Path(folder) / 'modules.json'
            graph.write_text('{"floor": ["core", "removed"]}')
            with mock.patch('netbox_spatial_lens.templatetags.lens.MODULES', graph):
                html = lens_scripts('floor')
        self.assertEqual(re.findall(r'rel="modulepreload" href="[^"]*/(\w+)\.js', html), ['core'])

    def test_a_missing_graph_preloads_nothing_and_still_loads_the_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch('netbox_spatial_lens.templatetags.lens.MODULES', Path(folder) / 'modules.json'):
                html = lens_scripts('floor')
        self.assertNotIn('modulepreload', html)
        self.assertRegex(html, r'<script type="module" src="[^"]*/floor\.js')
