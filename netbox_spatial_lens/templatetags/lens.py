"""
Template tags.
"""

from pathlib import Path

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from netbox.plugins import get_plugin_config

from netbox_spatial_lens import __version__

register = template.Library()

# The plugin's modules, each mapped as `lens/<name>` in every page's import map.
SCRIPTS = Path(__file__).resolve().parent.parent / 'static' / 'netbox_spatial_lens'


@register.simple_tag
def lens_static(path: str) -> str:
    """
    A static URL that changes whenever the file does, so a browser cannot serve a stale asset.

    NetBox serves plugin static files with far-future caching, so a browser that has loaded
    lens.css or a script once keeps using it. The symptom is not a missing file but a
    working page behaving like the previous version: an old event handler still bound, a rule
    that appears not to apply.

    Keyed on the file's modification time rather than on the plugin version. The version is
    the obvious choice and is wrong in exactly the case that matters most: during development
    it never changes, so every edit is served from cache and the fix appears not to work. The
    timestamp is right in both places, since a file changes when the plugin is upgraded too.
    """
    located = finders.find(path)
    return _versioned(path, Path(located) if located else None)


def _versioned(path: str, source: Path | None) -> str:
    if source:
        try:
            return f'{static(path)}?v={int(source.stat().st_mtime)}'
        except OSError:
            pass
    # A path the finders cannot resolve, such as a collected file on remote storage. The
    # version is a weaker key but better than none.
    return f'{static(path)}?v={__version__}'


@register.simple_tag
def lens_palette() -> str:
    """
    The semantic palette as CSS custom property declarations.
    """
    from django.utils.safestring import mark_safe

    from netbox_spatial_lens.palette import css_variables

    # The values are hex literals from a module in this package, never user input.
    return mark_safe(' '.join(css_variables()))


@register.filter
def num(value, places: int = 1) -> str:
    """
    A number as SVG, CSS and JavaScript read it: a point for the decimal mark, whatever the
    reader's language. Django writes `12,5` for a French reader, which none of the three parse.
    """
    return f'{float(value):.{int(places)}f}'


@register.filter
def json_facts(facts) -> str:
    """
    Label/value pairs as JSON, safe to sit in a data attribute.

    The hover card is built in the browser from what the server already resolved, so the page
    needs the pairs on the element rather than a second request per rack. `json.dumps` escapes
    the quotes and Django escapes the rest on its way into the attribute, so a rack named with
    an angle bracket stays a rack name.
    """
    import json

    return json.dumps([[str(label), str(value)] for label, value in (facts or ())])


def three_base() -> str:
    """
    Where Three.js loads from, ending in a slash, or '' when the 3D drawings are turned off.

    A copy of the `three` npm package, laid out as published: `three/addons/` is how Three.js's own
    examples import their controls, so the files under it load unchanged from any copy.
    """
    base = get_plugin_config('netbox_spatial_lens', 'three_base') or ''
    return f'{base}/' if base and not base.endswith('/') else base


def script_imports() -> dict[str, str]:
    """
    The import map of every page: each module of the plugin at a URL that changes with the file,
    so a browser never runs a stale module beside fresh ones, and Three.js when it is turned on.
    """
    # Keyed on the package's own copy, found without the static finders, which cost a page about
    # 1.5 ms over twenty modules.
    imports = {
        f'lens/{source.stem}': _versioned(f'netbox_spatial_lens/{source.name}', source)
        for source in sorted(SCRIPTS.glob('*.js'))
    }
    if base := three_base():
        imports.update({'three': f'{base}build/three.module.js', 'three/addons/': f'{base}examples/jsm/'})
    return imports


@register.simple_tag
def lens_import_map() -> str:
    """
    The page's import map, as the script tag the browser reads it from.

    `json_script` cannot be used: it writes `type="application/json"`, and a browser only
    resolves module specifiers from `type="importmap"`. The escaping is the same as
    `json_script`'s, so a URL holding an angle bracket cannot end the tag early.
    """
    import json

    from django.utils.safestring import mark_safe

    payload = json.dumps({'imports': script_imports()})
    payload = payload.replace('<', '\\u003C').replace('>', '\\u003E').replace('&', '\\u0026')
    return mark_safe(f'<script type="importmap">{payload}</script>')
