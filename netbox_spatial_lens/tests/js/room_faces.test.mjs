// What a room's devices wear in 3D, against a stand-in stage and canvas: a device of any shape gets a face, and an image
// never holds the room back.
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

/** A stage whose images resolve as `images` says: a texture, null for a failed one, a promise, or never. */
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
  const { faceOf } = roomFaces(stage(), [device('one-u', 482.6, 44.45), tall]);
  canvases.forEach((canvas) =>
    assert.ok(canvas.width <= PAGE && canvas.height <= PAGE, `${canvas.width} × ${canvas.height}`)
  );
  assert.ok(Math.abs(aspect(faceOf(tall, 'front')) - 254 / 2100) < 0.01, String(aspect(faceOf(tall, 'front'))));
});

/** A promise of a texture, and the function that hands it over. */
function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

/* Lets the image promises settle, then the pause that gathers images arriving together. */
async function arrive() {
  await new Promise((done) => setImmediate(done));
  mock.timers.tick(100);
}

test('every side wears its name at once, and an image that arrives is announced and worn whole', async () => {
  const front = deferred();
  const loaded = { image: 'front.png' };
  const slow = device('slow', 482.6, 44.45, { front: '/front.png', rear: '/never.png' });
  const faces = roomFaces(stage({ '/front.png': front.promise }), [slow]);
  assert.equal(faces.faceOf(slow, 'front').texture.image, canvases[0]);
  const heard = [];
  faces.onImages((urls) => heard.push([...urls]));
  front.resolve(loaded);
  await arrive();
  assert.deepEqual(heard, [['/front.png']]);
  assert.deepEqual(faces.faceOf(slow, 'front'), { texture: loaded, uv: [0, 0, 1, 1] });
  assert.equal(faces.faceOf(slow, 'rear').texture.image, canvases[0]);
});

test('images that arrive together are announced once, and a failed one is not', async () => {
  const one = device('one', 482.6, 44.45, { front: '/a.png', rear: '/b.png' });
  const two = device('two', 482.6, 44.45, { front: '/c.png', rear: '' });
  const faces = roomFaces(stage({ '/a.png': { image: 'a' }, '/b.png': { image: 'b' }, '/c.png': null }), [one, two]);
  const heard = [];
  faces.onImages((urls) => heard.push([...urls].sort()));
  await arrive();
  assert.deepEqual(heard, [['/a.png', '/b.png']]);
  assert.equal(faces.faceOf(two, 'front').texture.image, canvases[0]);
});
