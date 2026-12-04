"""
Where the reader left a drawing: the camera in 3D and the zoom in 2D, kept in the URL hash.

A colouring is a link with a new query string, so the page loads again; whatever is not in the
hash is lost on the way, and the reader had to find their corner of a hall of eighty racks again
after every colouring. The scripts cannot be run here, so this holds what they write and read.
"""

from pathlib import Path

from django.test import SimpleTestCase

import netbox_spatial_lens

STATIC = Path(netbox_spatial_lens.__file__).parent / 'static' / 'netbox_spatial_lens'


class KeepTheViewTest(SimpleTestCase):
    def test_the_3d_stage_keeps_its_camera_in_the_hash(self):
        script = (STATIC / 'stage3d.js').read_text()
        self.assertIn('lensState.set(CAMERA_KEY', script)
        self.assertIn('lensState.get(CAMERA_KEY)', script)

    def test_a_preset_is_one_of_the_stage_s_own(self):
        # Read off a plain object, a name such as "constructor" passed for a preset and broke the
        # stage of anybody who opened a link carrying it.
        script = (STATIC / 'stage3d.js').read_text()
        self.assertIn('Object.hasOwn(views, kept)', script)
        self.assertNotIn('if (views[kept])', script)

    def test_the_camera_is_written_only_once_the_stage_has_framed_it(self):
        # A stage hidden behind the 2D plan moves its camera before it is shown; written then, that
        # camera replaced the one the URL had asked for.
        script = (STATIC / 'stage3d.js').read_text()
        self.assertIn('if (!window.lensState || firstFrame !== FIRST_FRAME.DONE) return;', script)
        self.assertIn('firstFrame = FIRST_FRAME.DONE;', script)

    def test_the_camera_is_written_while_it_glides(self):
        # Written only once the camera had come to rest, a camera gliding for seconds on a slow
        # machine was not written at all, and the next colouring opened on an older view.
        script = (STATIC / 'stage3d.js').read_text()
        self.assertIn('if (writing) return;', script)
        self.assertNotIn('clearTimeout(settling)', script)

    def test_leaving_the_3d_room_reads_the_camera_as_it_stands(self):
        # A link that carries the hash, or the switch to the plan, must not wait for the next write.
        script = (STATIC / 'stage3d.js').read_text()
        self.assertIn("closest('a[data-lens-keep-state], [data-lens-floor-view]')", script)

    def test_the_plan_keeps_its_zoom_in_the_hash(self):
        script = (STATIC / 'zoom.js').read_text()
        self.assertIn('lensState.set(ZOOM_KEY', script)
        self.assertIn('lensState.get(ZOOM_KEY)', script)
