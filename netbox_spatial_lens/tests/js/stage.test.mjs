// The 3D stage draws on demand: what a turn of the camera costs, and what is left moving when the pointer lets go.
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

import { createStage } from '../../static/netbox_spatial_lens/stage3d.js';

/* Anything at all, for the parts of Three.js and of the page these tests do not look at: every
   property is another, a call or `new` gives another, and as a number it is 0. */
function anything() {
  /** @type {Record<string | symbol, unknown>} */
  const kept = {};
  return new Proxy(function () {}, {
    get(_target, key) {
      if (key === Symbol.toPrimitive) return () => 0;
      if (!(key in kept)) kept[key] = anything();
      return kept[key];
    },
    set(_target, key, value) {
      kept[key] = value;
      return true;
    },
    apply: () => anything(),
    construct: () => anything(),
  });
}

let frames = [];

function flush() {
  while (frames.length) frames.shift()(performance.now());
}

beforeEach(() => {
  frames = [];
  globalThis.requestAnimationFrame = (callback) => frames.push(callback);
  globalThis.window = { devicePixelRatio: 1, matchMedia: () => ({ matches: false }) };
  globalThis.document = anything();
  globalThis.MutationObserver = anything();
});

/* A stage on a renderer that notes, for every frame, whether it drew the shadow, the way Three.js
   decides it, and on camera controls whose events the test sends. */
function openStage() {
  let renderer = null;
  let controls = null;

  class Renderer {
    constructor() {
      renderer = this;
      this.shadowMap = { enabled: false, autoUpdate: true, needsUpdate: false };
      this.shadowPasses = [];
      this.domElement = anything();
      this.capabilities = anything();
    }

    setPixelRatio() {}

    render() {
      this.shadowPasses.push(this.shadowMap.autoUpdate || this.shadowMap.needsUpdate);
      this.shadowMap.needsUpdate = false;
    }
  }

  class Controls {
    constructor() {
      controls = this;
      this.enableDamping = false;
      this.target = anything();
      this.listeners = {};
    }

    addEventListener(type, listener) {
      this.listeners[type] ??= [];
      this.listeners[type].push(listener);
    }

    send(type) {
      (this.listeners[type] || []).forEach((listener) => listener({ type }));
    }

    update() {
      return false;
    }
  }

  const THREE = new Proxy({}, { get: (_target, key) => (key === 'WebGLRenderer' ? Renderer : anything()) });
  const stage = createStage(
    anything(),
    {
      THREE,
      OrbitControls: Controls,
      CSS2DRenderer: anything(),
      CSS2DObject: anything(),
      RoomEnvironment: anything(),
      mergeGeometries: anything(),
    },
    { state: anything(), exporter: anything() }
  );
  return { stage, renderer, controls };
}

test('the camera is not eased, so it stops where the pointer lets go', () => {
  const { controls } = openStage();
  assert.equal(controls.enableDamping, false);
});

test('the shadow is drawn again when the drawing changes, and not for a turn of the camera', () => {
  const { stage, renderer, controls } = openStage();
  stage.setBounds([0, 0, 0], [600, 2000, 1000]);
  flush();
  controls.send('change');
  flush();
  stage.requestRender();
  flush();
  assert.deepEqual(renderer.shadowPasses, [true, false, true]);
});
