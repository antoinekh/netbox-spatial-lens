// What a room's devices wear in 3D, against a stand-in stage and canvas: a device of any shape gets a face, and a lost image never holds the room back.
import assert from 'node:assert/strict';
import { afterEach, beforeEach, mock, test } from 'node:test';

import { roomFaces } from '../../static/netbox_spatial_lens/cabinet3d.js';

const PAGE = 2048;
const canvases = [];

beforeEach(function () {
  mock.timers.enable({ apis: ['setTimeout'] });
  canvases.length = 0;
  const context = {
    createLinearGradient: () => ({ addColorStop() {} }),
    fillRect() {},
    fillText() {},
  };
  globalThis.document = {
    createElement() {
      const canvas = { width: 0, height: 0, getContext: () => ({ ...context, canvas }) };
      canvases.push(canvas);
      return canvas;
    },
  };
});
afterEach(() => {
  mock.timers.reset();
  delete globalThis.document;
});

/** A stage whose images resolve as `images` says: a texture, null for a failed one, or never. */
function stage(images = {}) {
  return {
    THREE: {
      CanvasTexture: class {
        constructor(canvas) {
          this.image = canvas;
        }
      },
    },
    finishTexture: (texture) => texture,
    shade: (colour) => colour,
    imageTexture: (url) => (url in images ? Promise.resolve(images[url]) : new Promise(() => {})),
  };
}

function device(label, width, height, images = { front: '', rear: '' }) {
  return { label, colour: '#2f6fb0', box: [0, 0, 0, width, height, 600], images };
}

/* The face's width over its height in pixels of its page, which a face must keep from the device's front. */
function aspect({ texture, uv: [u0, v0, u1, v1] }) {
  return ((u1 - u0) * texture.image.width) / ((v1 - v0) * texture.image.height);
}

test('a device too tall for a page still gets its face, at the proportions of its front', async () => {
  const tall = device('tall', 254, 2100);
  const faceOf = await roomFaces(stage(), [device('one-u', 482.6, 44.45), tall]);
  canvases.forEach((canvas) =>
    assert.ok(canvas.width <= PAGE && canvas.height <= PAGE, `${canvas.width} × ${canvas.height}`)
  );
  assert.ok(Math.abs(aspect(faceOf(tall, 'front')) - 254 / 2100) < 0.01, String(aspect(faceOf(tall, 'front'))));
});

test('an image that never arrives gives way to the name face, and a loaded one is worn whole', async () => {
  const loaded = { image: 'front.png' };
  const slow = device('slow', 482.6, 44.45, { front: '/front.png', rear: '/never.png' });
  const waiting = roomFaces(stage({ '/front.png': loaded }), [slow]);
  await Promise.resolve();
  mock.timers.tick(3000);
  const faceOf = await waiting;
  assert.deepEqual(faceOf(slow, 'front'), { texture: loaded, uv: [0, 0, 1, 1] });
  assert.equal(faceOf(slow, 'rear').texture.image, canvases[0]);
});
