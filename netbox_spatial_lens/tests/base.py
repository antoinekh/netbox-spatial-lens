"""
Shared fixtures for the test suite.

Nothing here declares a test. A class carrying its own tests must never be subclassed for its
fixture: Python re-runs every one of those tests under the subclass, which inflates the count
without covering anything new.

The fixtures build the smallest inventory each subject needs. A rack with two servers and a
PDU exercises the elevation, the cabling and the power chain; anything larger only makes a
failure harder to read.
"""

import copy
import functools
import io
import json
import os
import re
import time
import types
from importlib import import_module
from pathlib import Path
from unittest import mock

from core.models import ObjectType
from dcim.models import (
    Cable,
    Device,
    DeviceRole,
    DeviceType,
    Interface,
    Manufacturer,
    PowerFeed,
    PowerOutlet,
    PowerPanel,
    PowerPort,
    Rack,
    Site,
)
from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings, tag
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from utilities.testing import create_test_user

from netbox_spatial_lens.colouring import Level, Reading, registry
from netbox_spatial_lens.models import Floor, RackPlacement

__all__ = (
    'BrowserTestCase',
    'LensTestCase',
    'assert_matches_schema',
    'budget_floor',
    'cable',
    'extension',
    'grant',
    'lens_settings',
    'make_device',
    'make_floor',
    'make_rack',
    'page_json',
    'place',
    'power_feed',
    'read',
    'read_devices',
)


class LensTestCase(TestCase):
    """
    A site, a manufacturer and the roles every other fixture needs.
    """

    @classmethod
    def setUpTestData(cls):
        cls.site, cls.manufacturer, cls.role, cls.switch_role = base_inventory()


def base_inventory() -> tuple[Site, Manufacturer, DeviceRole, DeviceRole]:
    """
    The site, the manufacturer and the two roles every fixture builds on.
    """
    return (
        Site.objects.create(name='Test site', slug='test-site'),
        Manufacturer.objects.create(name='Acme', slug='acme'),
        DeviceRole.objects.create(name='Compute', slug='compute', color='2196f3'),
        DeviceRole.objects.create(name='Access', slug='access', color='00bcd4'),
    )


def make_rack(site, name='R1', u_height=12, **kwargs):
    return Rack.objects.create(name=name, site=site, u_height=u_height, **kwargs)


def make_floor(site, name='Floor', width=10, depth=8):
    return Floor.objects.create(name=name, site=site, width=width, depth=depth)


def place(floor, rack, x=100, y=100, rotation=0):
    return RackPlacement.objects.create(floor=floor, rack=rack, x=x, y=y, rotation=rotation)


def rectangle_outline(x: float, y: float, width: float, depth: float) -> list[list[float]]:
    """An area's outline as a rectangle with its top-left corner at x, y: four corners, clockwise."""
    return [[x, y], [x + width, y], [x + width, y + depth], [x, y + depth]]


def device_image(colour: str) -> ContentFile:
    """
    A PNG at the proportions of a 1U front, for a device type's front or rear image.
    """
    from PIL import Image

    buffer = io.BytesIO()
    Image.new('RGB', (480, 44), colour).save(buffer, format='PNG')
    return ContentFile(buffer.getvalue())


def budget_floor(site, manufacturer, role, racks: int = 20, devices_per_rack: int = 20):
    """
    A floor of `racks` 42U racks in rows, each holding `devices_per_rack` 1U devices of one type.

    The fixture the 3D budgets are measured on: big enough that a cost per device shows. Every
    other rack holds a type with a front and a rear image, as a hall of identical servers beside
    one of a type nobody drew is; the images are written under `MEDIA_ROOT`.
    """
    floor = make_floor(site, name='Budget floor', width=30, depth=20)
    plain = DeviceType.objects.create(manufacturer=manufacturer, model='Budget 1U', slug='budget-1u', u_height=1)
    imaged = DeviceType(manufacturer=manufacturer, model='Budget 1U imaged', slug='budget-1u-imaged', u_height=1)
    imaged.front_image.save('budget-front.png', device_image('#3a6ea5'), save=False)
    imaged.rear_image.save('budget-rear.png', device_image('#5a5a5a'), save=False)
    imaged.save()
    for index in range(racks):
        device_type = imaged if index % 2 else plain
        rack = make_rack(site, name=f'B{index:02d}', u_height=42)
        place(floor, rack, x=200 + (index % 10) * 70, y=300 + (index // 10) * 400, rotation=180 * (index // 10))
        Device.objects.bulk_create(
            Device(
                name=f'b{index:02d}-{unit:02d}',
                device_type=device_type,
                role=role,
                site=site,
                rack=rack,
                position=unit,
                face='front',
                status='active',
            )
            for unit in range(1, devices_per_rack + 1)
        )
    return floor


def make_device(
    site,
    rack,
    name,
    role,
    manufacturer,
    position=1,
    u_height=1,
    interfaces=0,
    power_ports=0,
    outlets=0,
    full_depth=True,
    face='front',
    model=None,
):
    """
    A device and the ports it needs, created directly rather than from templates.

    Templates are how NetBox builds a real device, and going through them here would make each
    fixture a device type plus a template per port for no gain: these tests care what ports
    exist, not how they came to.
    """
    device_type = DeviceType.objects.create(
        manufacturer=manufacturer,
        model=model or f'{name}-type',
        slug=f'{name}-type'.lower(),
        u_height=u_height,
        is_full_depth=full_depth,
    )
    device = Device.objects.create(
        name=name,
        device_type=device_type,
        role=role,
        site=site,
        rack=rack,
        position=position,
        face=face,
        status='active',
    )
    for i in range(interfaces):
        Interface.objects.create(device=device, name=f'eth{i}', type='1000base-t')
    for i in range(power_ports):
        PowerPort.objects.create(device=device, name=f'psu{i}', allocated_draw=100, maximum_draw=200)
    for i in range(outlets):
        PowerOutlet.objects.create(
            device=device,
            name=f'outlet{i}',
            power_port=PowerPort.objects.filter(device=device).first(),
        )
    return device


def cable(a, b):
    """
    One cable joining two terminations.

    Built through `a_terminations` and `b_terminations` rather than by creating
    `CableTermination` rows directly. Those are what make NetBox construct the `CablePath`
    behind the cable, and without a path nothing can be traced: the link exists, the drawing
    shows it, and `trace()` returns nothing at all.
    """
    link = Cable(status='connected', a_terminations=[a], b_terminations=[b])
    link.save()
    return link


def power_feed(rack, name='feed', amperage=16, voltage=230, max_utilization=80):
    panel = PowerPanel.objects.create(site=rack.site, name=f'{name}-panel')
    return PowerFeed.objects.create(
        power_panel=panel,
        rack=rack,
        name=name,
        amperage=amperage,
        voltage=voltage,
        max_utilization=max_utilization,
        status='active',
    )


def lens_settings(**values) -> override_settings:
    """
    The plugin's settings with `values` changed, as a decorator or a context.
    """
    config = copy.deepcopy(settings.PLUGINS_CONFIG)
    config['netbox_spatial_lens'].update(values)
    return override_settings(PLUGINS_CONFIG=config)


def grant(user, model: str, actions=('view',), constraints=None) -> None:
    """
    One NetBox object permission, for a test that reads as a permission question.

    `model` is 'app_label.model'. `constraints` are NetBox's own object-level constraints, so
    a test can grant a user one rack of two and assert the other is nowhere on the page.
    """
    from users.models import ObjectPermission

    app, name = model.split('.')
    permission = ObjectPermission.objects.create(
        name=f'{model} {"-".join(actions)}', actions=list(actions), constraints=constraints or None
    )
    permission.users.add(user)
    permission.object_types.add(ObjectType.objects.get(app_label=app, model=name))


def read(level: Level, name: str, items, **context) -> dict[int, Reading]:
    """
    What the registered colouring `name` says of `items`, by item id.
    """
    return registry.get(level, name).evaluate(items, **context)


def read_devices(name: str, mounted) -> dict[int, Reading]:
    """
    What a device colouring says of the mounted devices of an elevation, by device id.
    """
    devices = [m.device for m in mounted]
    return read(Level.DEVICES, name, devices, mounted={m.device.pk: m for m in mounted})


def extension(source: str):
    """
    A patch under which this plugin has a `spatial_lens` module that runs `source` on import.

    The registry then finds it the way it finds the module of a real plugin. Reload the registry
    inside the patch, and again when the test ends.
    """
    app = apps.get_app_config('netbox_spatial_lens')

    def fake_import(name: str):
        if name != f'{app.name}.spatial_lens':
            return import_module(name)
        module = types.ModuleType(name)
        exec(source, module.__dict__)
        return module

    return mock.patch.multiple(
        'netbox_spatial_lens.colouring',
        import_module=fake_import,
        module_has_submodule=lambda package, name: package is app.module,
    )


# The schemas of the JSON the pages and the API hand to the scripts; the scripts are typed from them.
CONTRACTS = Path(__file__).parent.parent / 'contracts'

# NetBox installs it from 4.8, and sends a policy only when `SECURE_CSP` is set.
SENDS_CSP = 'django.middleware.csp.ContentSecurityPolicyMiddleware' in settings.MIDDLEWARE


@functools.cache
def _contracts() -> Registry:
    return Registry().with_resources(
        (path.name, Resource.from_contents(json.loads(path.read_text()))) for path in CONTRACTS.glob('*.json')
    )


def assert_matches_schema(test: TestCase, name: str, payload: object) -> None:
    """
    Fail `test` with every place where `payload` breaks the schema `contracts/<name>.json`.
    """
    schema = json.loads((CONTRACTS / f'{name}.json').read_text())
    validator = Draft202012Validator(schema, registry=_contracts())
    errors = [
        f'{"/".join(map(str, error.absolute_path)) or "(root)"}: {error.message}'
        for error in validator.iter_errors(payload)
    ]
    if errors:
        test.fail(f'{name} does not match its schema:\n' + '\n'.join(errors[:20]))


def page_json(response, element_id: str) -> object:
    """
    The JSON a page hands its scripts in `<script id="element_id">`, parsed as a script parses it.
    """
    html = response.content.decode()
    match = re.search(rf'<script[^>]*\bid="{re.escape(element_id)}"[^>]*>(.*?)</script>', html, re.S)
    if match is None:
        raise AssertionError(f'the page has no <script id="{element_id}">')
    return json.loads(match.group(1))


# A floor's Devices view is ready: its switch is pressed and no longer waiting for the devices.
DEVICES_READY = (
    "document.querySelector('[data-lens-rack-display=\"devices\"]')?.getAttribute('aria-pressed') === 'true'"
    ' && !document.querySelector(\'[data-lens-rack-display="devices"]\').disabled'
)


# Counts, in the page, the shader programs made, the texels of the textures sent to the GPU, and the
# draw calls of the last frame that drew.
WEBGL_COUNTER = """
(() => {
  const counts = { programs: 0, textureTexels: 0, lastFrameDraws: 0 };
  let drawn = 0;
  for (const proto of [WebGLRenderingContext.prototype, WebGL2RenderingContext.prototype]) {
    const createProgram = proto.createProgram;
    proto.createProgram = function (...args) {
      counts.programs++;
      return createProgram.apply(this, args);
    };
    // Level 0 only: the mipmaps add a third, whatever the texture.
    const texStorage2D = proto.texStorage2D;
    if (texStorage2D) {
      proto.texStorage2D = function (...args) {
        counts.textureTexels += args[3] * args[4];
        return texStorage2D.apply(this, args);
      };
    }
    const texImage2D = proto.texImage2D;
    proto.texImage2D = function (...args) {
      if (args[1] === 0) {
        const source = args[args.length - 1];
        counts.textureTexels += args.length >= 9 ? args[3] * args[4] : (source?.width || 0) * (source?.height || 0);
      }
      return texImage2D.apply(this, args);
    };
    const draws = ['drawElements', 'drawArrays', 'drawElementsInstanced', 'drawArraysInstanced', 'drawRangeElements'];
    for (const name of draws) {
      const draw = proto[name];
      if (!draw) continue;
      proto[name] = function (...args) {
        drawn++;
        return draw.apply(this, args);
      };
    }
  }
  const nextFrame = window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame = (callback) =>
    nextFrame((time) => {
      drawn = 0;
      callback(time);
      if (drawn) counts.lastFrameDraws = drawn;
    });
  window.__lensWebgl = counts;
})();
"""


# The npm copies of what the pages load from a CDN by default, at the same releases, which `test_pins.py` holds.
NODE_MODULES = Path(__file__).resolve().parents[2] / 'node_modules'
CONTENT_TYPES = {'.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css'}


def local_copies() -> dict[str, Path]:
    """
    Each CDN URL a page loads, or the start of a whole package's URLs, and the local file or folder that serves it.
    """
    from netbox.plugins import get_plugin_config

    from netbox_spatial_lens.templatetags.lens import three_base

    def setting(name: str) -> str:
        return get_plugin_config('netbox_spatial_lens', name)

    maplibre = NODE_MODULES / 'maplibre-gl' / 'dist'
    copies = {
        three_base(): NODE_MODULES / 'three',
        setting('map_js'): maplibre / 'maplibre-gl.js',
        setting('map_css'): maplibre / 'maplibre-gl.css',
    }
    # An empty setting turns its drawing off, and would otherwise catch every request.
    return {url: local for url, local in copies.items() if url}


def serve_local_copies(context) -> None:
    """
    Answer the CDN requests of a Playwright `context` from `node_modules`, so that a test never waits on a
    network it does not own.
    """

    def answer(url: str, local: Path):
        def fulfil(route) -> None:
            path = local / route.request.url.removeprefix(url).split('?')[0] if local.is_dir() else local
            # A module from another origin runs only with a CORS header.
            route.fulfill(
                path=path,
                content_type=CONTENT_TYPES.get(path.suffix, 'application/octet-stream'),
                headers={'Access-Control-Allow-Origin': '*'},
            )

        return fulfil

    for url, local in local_copies().items():
        if not local.exists():
            raise AssertionError(f'{local} is missing: run npm ci, the browser tests serve it in place of {url}')
        context.route(f'{url}**' if local.is_dir() else url, answer(url, local))


@tag('browser')
class BrowserTestCase(StaticLiveServerTestCase):
    """
    A live server and Chromium pages logged in as a superuser, for what only a running script shows.

    Chromium is the dev stack's `browser` service when `LENS_BROWSER_WS` names it, and one launched
    here otherwise, as in CI. Either way it shares this machine's network and loads the live
    server at localhost, an origin it trusts.
    """

    # Long enough for a 3D drawing on CI's software renderer.
    TIMEOUT_MS = 30_000

    @classmethod
    def setUpClass(cls):
        # Playwright's sync API keeps an event loop in this thread, beside which Django refuses ORM calls.
        os.environ.setdefault('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
        super().setUpClass()
        from playwright.sync_api import sync_playwright

        cls.playwright = sync_playwright().start()
        endpoint = os.environ.get('LENS_BROWSER_WS')
        cls.browser = cls.playwright.chromium.connect(endpoint) if endpoint else cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        super().tearDownClass()

    def setUp(self):
        self.site, self.manufacturer, self.role, self.switch_role = base_inventory()
        self.user = create_test_user('browser')
        self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        self.errors = {}

    @property
    def base_url(self) -> str:
        return f'http://localhost:{self.server_thread.port}'

    def open(self, path: str):
        """
        A new page at `path`, logged in, counting WebGL calls and keeping every console error.
        """
        context = self.browser.new_context(viewport={'width': 1400, 'height': 900})
        self.addCleanup(context.close)
        session = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        context.add_cookies([{'name': settings.SESSION_COOKIE_NAME, 'value': session, 'url': self.base_url}])
        serve_local_copies(context)
        context.add_init_script(WEBGL_COUNTER)
        page = context.new_page()
        page.set_default_timeout(self.TIMEOUT_MS)
        errors = self.errors.setdefault(page, [])
        page.on('console', lambda message: message.type == 'error' and errors.append(message.text))
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'{self.base_url}{path}')
        return page

    def console_errors(self, page) -> list[str]:
        return list(self.errors.get(page, []))

    def wait_for(self, page, condition: str) -> None:
        """
        Wait until the JavaScript expression `condition` is true in `page`.
        """
        # Polled from here: Playwright's own polling runs the condition through eval in the page,
        # which a Content Security Policy refuses.
        deadline = time.monotonic() + self.TIMEOUT_MS / 1000
        while not page.evaluate(condition):
            if time.monotonic() >= deadline:
                self.fail(
                    f'{condition} never held on {page.url} ("{page.title()}"); '
                    f'console errors: {self.console_errors(page)}'
                )
            page.wait_for_timeout(50)

    def wait_until_still(self, page, expression: str, still_ms: int = 300) -> object:
        """
        The value of the JavaScript expression `expression` in `page` once it has not changed for `still_ms`.
        """
        deadline = time.monotonic() + self.TIMEOUT_MS / 1000
        value, since = page.evaluate(expression), time.monotonic()
        while time.monotonic() < deadline:
            page.wait_for_timeout(50)
            current = page.evaluate(expression)
            if current != value:
                value, since = current, time.monotonic()
            elif (time.monotonic() - since) * 1000 >= still_ms:
                return value
        raise self.failureException(
            f'{expression} never came to rest on {page.url}; console errors: {self.console_errors(page)}'
        )

    def webgl_counts(self, page) -> dict[str, int]:
        """
        The shader programs made so far, and the draw calls of the last frame that drew.
        """
        return page.evaluate('({ ...window.__lensWebgl })')
