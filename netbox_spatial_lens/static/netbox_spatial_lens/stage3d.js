/*
 * A 3D stage: what every Three.js drawing in the plugin has in common.
 *
 * The rack and the floor draw different things, and set them up the same way: Three.js loaded
 * through the page's import map, a renderer with the same light and the same shadow on the
 * ground, labels as page elements over the canvas, a hover card, a click that is not a drag, a
 * camera that frames what is drawn and moves between named views, and the buttons on the stage
 * for those views, the names and full screen. That is all here, once. A drawing builds its own
 * meshes on the stage it is handed and says what the pointer can pick.
 *
 * Three.js is never imported statically. A page whose `three_base` setting is empty, or whose
 * copy cannot be reached, still loads this module, and the stage then says why it is empty
 * rather than staying blank.
 *
 * It draws on demand: a frame is rendered when the camera moves, a texture arrives or a drawing
 * asks for one, and not otherwise, so a stage nobody is moving costs nothing.
 */

/**
 * A hover card as a stage shows it: a title, plain lines, and what a click does.
 * @typedef {{ title: string, lines?: string[], action?: string | null }} StageCard
 */

/**
 * What the pointer can reach on a stage, as the drawing tells it. A target is whatever the
 * drawing picks, so its type is the drawing's own.
 * @typedef {object} Picking
 * @property {() => import('three').Object3D[]} objects The meshes to test.
 * @property {(hits: import('three').Intersection[]) => any} choose The target the sorted hits name, or null.
 * @property {(target: any) => StageCard | null} describe
 * @property {(target: any) => void} hover
 * @property {(target: any, event: MouseEvent) => void} click
 * @property {(target: any, event: MouseEvent) => void} [open] What a double click does, if anything.
 */

// What a stage reaches before its drawing says what can be picked: nothing.
const NO_PICKING = Object.freeze(
  /** @type {Picking} */ ({ objects: () => [], choose: () => null, describe: () => null, hover() {}, click() {} })
);

/**
 * What a drawing is handed to draw on: Three.js, the scene and its camera, and what every drawing
 * shares, from textures and labels to the pointer and the camera presets.
 * @typedef {object} Stage
 * @property {typeof import('three')} THREE
 * @property {typeof import('three/addons/utils/BufferGeometryUtils.js').mergeGeometries} mergeGeometries
 * @property {import('three').Scene} scene
 * @property {import('three').PerspectiveCamera} camera
 * @property {import('three/addons/controls/OrbitControls.js').OrbitControls} controls
 * @property {() => void} requestRender
 * @property {<T extends import('three').Texture>(texture: T) => T} finishTexture
 * @property {(url: string) => Promise<import('three').Texture | null>} imageTexture
 * @property {(hex: string, amount: number) => string} shade
 * @property {(material: import('three').Material, opacity: number) => void} setOpacity
 * @property {(text: string, className: string, options?: { spaced?: boolean }) => import('three/addons/renderers/CSS2DRenderer.js').CSS2DObject} label
 * @property {(points: number[][], radius: number) => import('three').CurvePath<import('three').Vector3>} roundedPath
 * @property {(min: number[], max: number[], options?: { sun?: number[] }) => void} setBounds
 * @property {(name: string, options?: { animate?: boolean }) => void} lookFrom
 * @property {(hook: () => void) => void} beforeLabels Called after each frame is drawn and before its labels are.
 * @property {(handler: () => void) => void} onThemeChange
 * @property {() => boolean} showNames
 * @property {(handler: (shown: boolean) => void) => void} onNames
 * @property {() => any} hovered The target under the pointer, or null.
 * @property {(options: Picking) => void} setPicking
 * @property {(viewDirections: Record<string, number[]>, view: string, options?: { names?: boolean }) => void} start
 */

// The key of the URL hash the camera is kept under.
const CAMERA_KEY = 'camera';
// How long a camera move takes, in milliseconds.
const CAMERA_MOVE = 650;

/* The camera a URL asks for: one of `presets` by its name, or where the camera stands and what it
   looks at as six numbers. Anything else is ignored, and the drawing opens on its own first view. */
/**
 * @param {string | undefined} kept
 * @param {Record<string, unknown>} presets
 * @returns {{ view: string } | { at: number[] } | null}
 */
export function cameraFromUrl(kept, presets) {
  if (!kept) return null;
  if (Object.hasOwn(presets, kept)) return { view: kept };
  const numbers = kept.split(',').map(Number);
  return numbers.length === 6 && numbers.every(Number.isFinite) ? { at: numbers } : null;
}
// A press that moves further than this, in pixels, is a drag of the camera and not a click.
const CLICK_TOLERANCE = 5;
// The layer the pointer is tested against. Only pickable meshes are on it, and the camera does
// not draw it, so a drawing can add fat invisible meshes to make thin things easy to hit.
export const PICK_LAYER = 1;

// The sides of a Three.js BoxGeometry in the order it lays out its vertices, four a side, and its index, six a
// side; `tests/js/box.test.mjs` holds the release the plugin loads to it.
export const BOX_SIDE = Object.freeze({ PLUS_X: 0, MINUS_X: 1, PLUS_Y: 2, MINUS_Y: 3, PLUS_Z: 4, MINUS_Z: 5 });
/** @typedef {typeof BOX_SIDE[keyof typeof BOX_SIDE]} BoxSide */
const BOX_VERTICES_A_SIDE = 4;
const BOX_INDICES_A_SIDE = 6;

/**
 * The index of the box `sides`, in the order given.
 * @param {ArrayLike<number>} index A BoxGeometry's own index.
 * @param {BoxSide[]} sides
 * @returns {number[]}
 */
export function boxIndices(index, sides) {
  return sides.flatMap((side) => Array.from(index).slice(side * BOX_INDICES_A_SIDE, (side + 1) * BOX_INDICES_A_SIDE));
}

/**
 * @param {number} vertex A vertex of a BoxGeometry.
 * @returns {BoxSide}
 */
export function boxSideOf(vertex) {
  return /** @type {BoxSide} */ (Math.floor(vertex / BOX_VERTICES_A_SIDE));
}

/* The finish of a cabinet, shared by every drawing of one so a rack looks the same in the room as
 * it does when you look inside it. A mid graphite, and only half metallic: the environment the
 * stage lights with is dim, and a fully metallic surface reflects that dimness back as black
 * whatever its colour. */
export const CABINET_FINISH = {
  frame: { color: 0x6b7480, metalness: 0.35, roughness: 0.5 },
  rail: { color: 0x8a939f, metalness: 0.45, roughness: 0.4 },
  // A device's chassis, a shade darker than the frame it is bolted into.
  chassis: { color: 0x59616c, metalness: 0.4, roughness: 0.45 },
  // The part of a door a reading has not filled.
  door: { color: 0x4b535e, metalness: 0.2, roughness: 0.5 },
};

/* Go to a URL the way a link would: in a new tab for a middle click or with Ctrl or Cmd held,
   since a drawing on a canvas has no link for the browser to do that itself. */
/**
 * @param {string | null | undefined} url
 * @param {MouseEvent} [event]
 */
export function follow(url, event) {
  if (!url) return;
  if (event && (event.button === 1 || event.ctrlKey || event.metaKey)) window.open(url, '_blank', 'noopener');
  else window.location.href = url;
}

/* A failure the reader can act on, shown on the stage as it is worded. */
export class ReaderError extends Error {}

function hasWebGL() {
  try {
    const canvas = document.createElement('canvas');
    return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl'));
  } catch {
    return false;
  }
}

export function isDark() {
  return document.documentElement.getAttribute('data-bs-theme') === 'dark';
}

export function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/* Whether white or near-black text reads better on a colour, by its relative luminance. */
/** @param {string} hex */
export function textOn(hex) {
  const value = parseInt(hex.replace('#', ''), 16);
  /** @param {number} shift */
  const channel = (shift) => {
    const c = ((value >> shift) & 255) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const luminance = 0.2126 * channel(16) + 0.7152 * channel(8) + 0.0722 * channel(0);
  return luminance > 0.36 ? '#111827' : '#ffffff';
}

/**
 * @param {{ enabled: boolean, threeBase: string }} config
 * @param {string} noun
 */
async function loadThree(config, noun) {
  if (!config.enabled) {
    throw new ReaderError(`The ${noun} drawing is turned off: the three_base setting is empty.`);
  }
  if (!hasWebGL()) {
    throw new ReaderError(
      `The ${noun} view needs WebGL, and this browser has none. Turn on hardware acceleration, or use another browser.`
    );
  }
  try {
    const [THREE, controls, labels, environment, geometryUtils] = await Promise.all([
      import('three'),
      import('three/addons/controls/OrbitControls.js'),
      import('three/addons/renderers/CSS2DRenderer.js'),
      import('three/addons/environments/RoomEnvironment.js'),
      import('three/addons/utils/BufferGeometryUtils.js'),
    ]);
    return { THREE, ...controls, ...labels, ...environment, mergeGeometries: geometryUtils.mergeGeometries };
  } catch (error) {
    console.warn('netbox-spatial-lens:', error);
    throw new ReaderError(
      `The ${noun} view could not load Three.js from ${config.threeBase}. Point the three_base setting at a copy this browser can reach.`
    );
  }
}

/**
 * Load Three.js, build a drawing on the stage, and uncover it.
 *
 * `build(stage)` draws on the stage it is given and ends by calling `stage.start(view)`.
 * Resolves to true when the drawing is up, and to false when it could not be drawn, with the
 * reason left on the stage. The stage keeps its camera and its names in `state`, and registers
 * with `exporter`.
 *
 * @param {Element} element
 * @param {{ enabled: boolean, threeBase: string }} config
 * @param {string} noun
 * @param {(stage: Stage) => void} build
 * @param {{ state: import('lens/state').ViewState, exporter: import('lens/export').Exporter }} page
 * @returns {Promise<boolean>}
 */
export async function openStage(element, config, noun, build, page) {
  const message = /** @type {HTMLElement} */ (element.querySelector('[data-lens-3d-message]'));
  try {
    const lib = await loadThree(config, noun);
    build(createStage(element, lib, page));
    message.hidden = true;
    return true;
  } catch (error) {
    message.textContent =
      error instanceof ReaderError
        ? error.message
        : `The ${noun} view could not be drawn. The browser console has the detail.`;
    message.classList.add('is-error');
    message.hidden = false;
    if (!(error instanceof ReaderError)) console.warn(`netbox-spatial-lens could not draw the ${noun}:`, error);
    return false;
  }
}

/**
 * @param {Element} element
 * @param {Awaited<ReturnType<typeof loadThree>>} lib
 * @param {{ state: import('lens/state').ViewState, exporter: import('lens/export').Exporter }} page
 * @returns {Stage}
 */
function createStage(element, lib, { state, exporter }) {
  const { THREE, OrbitControls, CSS2DRenderer, CSS2DObject, RoomEnvironment, mergeGeometries } = lib;

  const host = /** @type {HTMLElement} */ (element.querySelector('[data-lens-3d-canvas]'));
  const tip = /** @type {HTMLElement} */ (element.querySelector('[data-lens-3d-tip]'));
  const controlsBar = /** @type {HTMLElement} */ (element.querySelector('[data-lens-3d-controls]'));

  /* ----------------------------------------------------------------------
   * Renderer, light, camera
   * ------------------------------------------------------------------- */

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  // Neutral rather than filmic: device images are photographs of real faceplates, and a filmic
  // curve shifts their colours away from what is printed on the hardware.
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  host.appendChild(renderer.domElement);

  const labelRenderer = new CSS2DRenderer();
  labelRenderer.domElement.classList.add('lens-3d__labels');
  host.appendChild(labelRenderer.domElement);

  const scene = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.55;
  scene.add(new THREE.HemisphereLight(0xdfe8f5, 0x3a3f47, 0.7));

  const key = new THREE.DirectionalLight(0xffffff, 1.6);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  key.shadow.bias = -0.0004;
  scene.add(key, key.target);

  /* The ground shows shadows and nothing else. A view may lay a floor at the same height (the
     room's slab does), and two surfaces at one height are told apart by rounding alone, pixel by
     pixel: the shadow then came and went in stripes as the camera moved. So the ground is drawn
     pulled a little towards the camera, which settles that tie the same way in every frame, and
     it leaves no depth behind, so it hides nothing that is drawn after it. */
  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(1, 1),
    new THREE.ShadowMaterial({
      opacity: 0.2,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const camera = new THREE.PerspectiveCamera(32, 1, 10, 80000);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.09;
  controls.screenSpacePanning = true;

  /* ----------------------------------------------------------------------
   * Drawing on demand
   * ------------------------------------------------------------------- */

  let frame = 0;
  /** @typedef {{ start: number, fromPosition: import('three').Vector3, fromTarget: import('three').Vector3, to: { position: import('three').Vector3, target: import('three').Vector3 } }} Tween */
  /** @type {Tween | null} */
  let tween = null;
  /** @type {(() => void)[]} */
  const beforeLabels = [];

  function requestRender() {
    if (!frame) frame = requestAnimationFrame(render);
  }

  /** @param {number} now */
  function render(now) {
    frame = 0;
    if (tween) stepTween(tween, now);
    const moving = controls.update();
    renderer.render(scene, camera);
    beforeLabels.forEach((hook) => hook());
    labelRenderer.render(scene, camera);
    spaceLabels();
    if (moving || tween) requestRender();
  }

  controls.addEventListener('change', requestRender);

  /* ----------------------------------------------------------------------
   * Materials, textures and labels
   * ------------------------------------------------------------------- */

  const anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  const loader = new THREE.TextureLoader();
  /** @type {Map<string, Promise<import('three').Texture | null>>} */
  const imageTextures = new Map();

  /**
   * @template {import('three').Texture} T
   * @param {T} texture
   * @returns {T}
   */
  function finishTexture(texture) {
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = anisotropy;
    return texture;
  }

  /* One texture per image URL, shared by everything that shows it. Resolves to null when the
     image cannot be loaded, so the caller can fall back to a colour. */
  /**
   * @param {string} url
   * @returns {Promise<import('three').Texture | null>}
   */
  function imageTexture(url) {
    if (!imageTextures.has(url)) {
      imageTextures.set(
        url,
        new Promise(function (resolve) {
          loader.load(
            url,
            (texture) => resolve(finishTexture(texture)),
            undefined,
            function () {
              console.warn(`netbox-spatial-lens: could not load ${url}`);
              resolve(null);
            }
          );
        })
      );
    }
    return /** @type {Promise<import('three').Texture | null>} */ (imageTextures.get(url));
  }

  /**
   * @param {string} hex
   * @param {number} amount
   */
  function shade(hex, amount) {
    const colour = new THREE.Color(hex);
    colour.offsetHSL(0, 0, amount);
    return `#${colour.getHexString()}`;
  }

  /**
   * @param {import('three').Material} material
   * @param {number} opacity
   */
  function setOpacity(material, opacity) {
    const transparent = opacity < 1;
    // Blending is part of the compiled material, so a change of `transparent` has to recompile
    // it; a change of the opacity alone does not.
    if (material.transparent !== transparent) material.needsUpdate = true;
    material.transparent = transparent;
    material.opacity = opacity;
    material.depthWrite = !transparent;
  }

  // The labels that give way to one another, so two names never sit on top of each other.
  /** @type {import('three/addons/renderers/CSS2DRenderer.js').CSS2DObject[]} */
  const spaced = [];
  // Pixels kept clear between two labels.
  const LABEL_GAP = 3;

  /* A label over the canvas. A `spaced` one is hidden while a nearer label covers its place: a
     room of eighty cabinets seen from a corner projects their names onto each other, and a pile
     of half-covered names reads as none. `userData.priority` keeps a label whatever is nearer,
     which is how the name of the thing under the pointer stays on show. */
  /**
   * @param {string} text
   * @param {string} className
   * @param {{ spaced?: boolean }} [options]
   */
  function label(text, className, { spaced: givesWay = false } = {}) {
    const node = document.createElement('div');
    node.className = className;
    node.textContent = text;
    const object = new CSS2DObject(node);
    if (givesWay) spaced.push(object);
    return object;
  }

  const labelPoint = new THREE.Vector3();

  function spaceLabels() {
    if (!spaced.length) return;
    const width = host.clientWidth;
    const height = host.clientHeight;
    /** @type {{ node: HTMLElement, priority: number, depth: number, left: number, top: number, right: number, bottom: number }[]} */
    const boxes = [];
    spaced.forEach(function (object) {
      const node = object.element;
      if (!object.visible || node.style.display === 'none') return;
      // Measured once: the text of a label does not change, and reading a size forces a layout.
      if (!object.userData.size && node.offsetWidth) {
        object.userData.size = { w: node.offsetWidth, h: node.offsetHeight };
      }
      const size = object.userData.size;
      if (!size) return;
      object.getWorldPosition(labelPoint).project(camera);
      const left = (labelPoint.x * 0.5 + 0.5) * width - size.w * object.center.x;
      const top = (-labelPoint.y * 0.5 + 0.5) * height - size.h * object.center.y;
      boxes.push({
        node,
        priority: object.userData.priority ? 1 : 0,
        depth: labelPoint.z,
        left: left - LABEL_GAP,
        top: top - LABEL_GAP,
        right: left + size.w + LABEL_GAP,
        bottom: top + size.h + LABEL_GAP,
      });
    });
    // Nearest first, so the label that gives way is the one further from the reader.
    boxes.sort((a, b) => b.priority - a.priority || a.depth - b.depth);
    /** @type {typeof boxes} */
    const kept = [];
    boxes.forEach(function (box) {
      const covered = kept.some(
        (other) => box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top
      );
      // `visibility`, because the label renderer owns `display`.
      box.node.style.visibility = covered ? 'hidden' : '';
      if (!covered) kept.push(box);
    });
  }

  /* A polyline with its corners rounded. Each corner is cut back along both of its segments,
     never by more than half of either, and bridged with a quadratic curve. */
  /**
   * @param {number[][]} points
   * @param {number} radius
   */
  function roundedPath(points, radius) {
    const vectors = points.map((p) => new THREE.Vector3(p[0], p[1], p[2]));
    /** @type {import('three').CurvePath<import('three').Vector3>} */
    const path = new THREE.CurvePath();
    let from = vectors[0];
    for (let i = 1; i < vectors.length - 1; i += 1) {
      const corner = vectors[i];
      const before = vectors[i - 1];
      const after = vectors[i + 1];
      const cut = Math.min(radius, corner.distanceTo(before) / 2, corner.distanceTo(after) / 2);
      const entry = corner.clone().lerp(before, cut / Math.max(corner.distanceTo(before), 1e-6));
      const exit = corner.clone().lerp(after, cut / Math.max(corner.distanceTo(after), 1e-6));
      if (from.distanceTo(entry) > 0.01) path.add(new THREE.LineCurve3(from, entry));
      if (cut > 0.01) path.add(new THREE.QuadraticBezierCurve3(entry, corner, exit));
      from = exit;
    }
    path.add(new THREE.LineCurve3(from, vectors[vectors.length - 1]));
    return path;
  }

  /** @type {(() => void)[]} */
  const themeHandlers = [];
  new MutationObserver(function () {
    themeHandlers.forEach((handler) => handler());
    requestRender();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-bs-theme'] });

  /* ----------------------------------------------------------------------
   * What is drawn, and the camera framing it
   * ------------------------------------------------------------------- */

  /** @type {import('three').Vector3[]} */
  const corners = [];
  const boundsCentre = new THREE.Vector3();
  /** @type {Record<string, import('three').Vector3>} */
  let views = {};

  /* The box everything drawn fits in, in scene units. Places the light, the shadow and the
     ground around it, and is what every view frames. `sun` is the direction the light comes
     from: a tall cabinet reads best lit from the side, a room from nearly overhead, where its
     shadows stay inside it. */
  /**
   * @param {number[]} min
   * @param {number[]} max
   * @param {{ sun?: number[] }} [options]
   */
  function setBounds(min, max, { sun = [0.9, 1.4, 1.1] } = {}) {
    corners.length = 0;
    [min[0], max[0]].forEach(function (x) {
      [min[1], max[1]].forEach(function (y) {
        [min[2], max[2]].forEach((z) => corners.push(new THREE.Vector3(x, y, z)));
      });
    });
    boundsCentre.set((min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2);
    const size = Math.max(max[0] - min[0], max[1] - min[1], max[2] - min[2]);

    key.position.set(boundsCentre.x + size * sun[0], max[1] + size * sun[1], boundsCentre.z + size * sun[2]);
    key.target.position.set(boundsCentre.x, 0, boundsCentre.z);
    const reach = size * 1.2;
    Object.assign(key.shadow.camera, {
      left: -reach,
      right: reach,
      top: reach,
      bottom: -reach,
      near: 10,
      far: size * 6,
    });
    key.shadow.camera.updateProjectionMatrix();

    ground.scale.set(size * 12, size * 12, 1);
    ground.position.set(boundsCentre.x, 0, boundsCentre.z);

    controls.minDistance = size * 0.15;
    controls.maxDistance = size * 8;
    // The near plane scales with what is drawn. Fixed at a few millimetres, a room ten metres
    // across has too little depth precision left to tell a door from the cabinet behind it, and
    // the two flicker through each other in stripes.
    camera.near = size * 0.005;
    camera.far = size * 40;
    camera.updateProjectionMatrix();
    controls.target.copy(boundsCentre);
  }

  /* Where the camera stands to fit every corner when looking along `direction`.
   *
   * Fitted to the box rather than to a sphere round it: a sphere is the box's diagonal in every
   * direction, which left a front view of a tall narrow cabinet with most of the stage empty.
   * Each corner needs the camera far enough back that it falls inside both halves of the view,
   * counting how much nearer to the camera the corner already is. */
  /** @param {import('three').Vector3} direction */
  function framing(direction) {
    const forward = direction.clone().normalize();
    const worldUp = Math.abs(forward.y) > 0.999 ? new THREE.Vector3(0, 0, -1) : new THREE.Vector3(0, 1, 0);
    const right = new THREE.Vector3().crossVectors(worldUp, forward).normalize();
    const up = new THREE.Vector3().crossVectors(forward, right);
    const tanV = Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2);
    const tanH = tanV * camera.aspect;
    let distance = 0;
    corners.forEach(function (corner) {
      const offset = corner.clone().sub(boundsCentre);
      const towards = offset.dot(forward);
      distance = Math.max(
        distance,
        Math.abs(offset.dot(right)) / tanH + towards,
        Math.abs(offset.dot(up)) / tanV + towards
      );
    });
    return {
      position: boundsCentre.clone().add(forward.multiplyScalar(distance * 1.08)),
      target: boundsCentre.clone(),
    };
  }

  /** @param {number} t */
  function easeInOut(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
  }

  /**
   * @param {Tween} move
   * @param {number} now
   */
  function stepTween(move, now) {
    const t = Math.min(1, (now - move.start) / CAMERA_MOVE);
    const k = easeInOut(t);
    camera.position.lerpVectors(move.fromPosition, move.to.position, k);
    controls.target.lerpVectors(move.fromTarget, move.to.target, k);
    if (t >= 1) tween = null;
  }

  // The preset the camera stands on, or null once the reader has moved it.
  /** @type {string | null} */
  let activeView = null;

  /* Where the camera is, kept in the URL hash like the names: a reload, a shared link or another
     colouring picked from the toolbar opens the drawing as the reader left it. A preset is kept by
     its name, so it is fitted again to a stage of another shape; a view turned by hand, by where
     the camera stands and what it looks at, in whole scene units. */
  // Until the stage first has a size the camera is not the reader's: a stage hidden behind the 2D
  // plan has not applied the camera the URL asked for, and writing its stand-in would replace it.
  const FIRST_FRAME = Object.freeze({ WAITING: 'waiting', DONE: 'done' });
  /** @type {typeof FIRST_FRAME[keyof typeof FIRST_FRAME]} */
  let firstFrame = FIRST_FRAME.WAITING;

  function keepCamera() {
    if (firstFrame !== FIRST_FRAME.DONE) return;
    const kept = activeView || [...camera.position.toArray(), ...controls.target.toArray()].map(Math.round).join(',');
    state.set(CAMERA_KEY, [kept]);
  }

  // A preset is kept as it is picked, before the camera starts to glide, so a link followed at
  // once carries it.
  /** @param {string | null} name */
  function markView(name) {
    activeView = name;
    controlsBar.querySelectorAll('[data-lens-view]').forEach(function (button) {
      button.classList.toggle('active', button.dataset.lensView === name);
    });
    keepCamera();
  }

  /**
   * @param {string} name
   * @param {{ animate?: boolean }} [options]
   */
  function lookFrom(name, { animate = true } = {}) {
    const to = framing(views[name]);
    markView(name);
    if (!animate || prefersReducedMotion()) {
      tween = null;
      camera.position.copy(to.position);
      controls.target.copy(to.target);
      controls.update();
      return requestRender();
    }
    tween = {
      start: performance.now(),
      fromPosition: camera.position.clone(),
      fromTarget: controls.target.clone(),
      to,
    };
    requestRender();
  }

  // A drag of the camera leaves every preset: none of them describes the view any more.
  controls.addEventListener('start', function () {
    tween = null;
    markView(null);
  });

  controls.addEventListener('change', keepCamera);

  /* ----------------------------------------------------------------------
   * The pointer
   * ------------------------------------------------------------------- */

  const raycaster = new THREE.Raycaster();
  raycaster.layers.set(PICK_LAYER);
  const pointer = new THREE.Vector2();
  /** @type {Picking} */
  let picking = NO_PICKING;
  /** @type {any} */
  let hovered = null;
  /** @type {PointerEvent | null} */
  let pendingMove = null;
  /** @type {{ x: number, y: number, button: number } | null} */
  let pressed = null;

  /** @param {import('three').Object3D} object */
  function shown(object) {
    for (let node = /** @type {import('three').Object3D | null} */ (object); node; node = node.parent) {
      if (!node.visible) return false;
    }
    return true;
  }

  /**
   * @param {number} clientX
   * @param {number} clientY
   */
  function hitAt(clientX, clientY) {
    const box = renderer.domElement.getBoundingClientRect();
    pointer.set(((clientX - box.left) / box.width) * 2 - 1, -((clientY - box.top) / box.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    // A raycaster tests hidden meshes too, and something hidden, or inside a hidden group, must
    // not take the pointer.
    const hits = raycaster.intersectObjects(picking.objects(), false).filter((hit) => shown(hit.object));
    return picking.choose(hits);
  }

  /**
   * @param {any} target
   * @param {number} clientX
   * @param {number} clientY
   */
  function showTip(target, clientX, clientY) {
    const card = target ? picking.describe(target) : null;
    if (!card) {
      tip.hidden = true;
      return;
    }
    tip.replaceChildren();
    const title = document.createElement('strong');
    title.textContent = card.title;
    tip.appendChild(title);
    (card.lines || []).forEach(function (line) {
      const row = document.createElement('div');
      row.textContent = line;
      tip.appendChild(row);
    });
    if (card.action) {
      const action = document.createElement('div');
      action.className = 'lens-card__action';
      action.textContent = card.action;
      tip.appendChild(action);
    }
    tip.hidden = false;
    const box = element.getBoundingClientRect();
    tip.style.left = `${Math.min(clientX - box.left + 14, box.width - tip.offsetWidth - 8)}px`;
    tip.style.top = `${Math.min(clientY - box.top + 14, box.height - tip.offsetHeight - 8)}px`;
  }

  /** @param {any} target */
  function setHovered(target) {
    if (target === hovered) return;
    hovered = target;
    picking.hover(target);
  }

  renderer.domElement.addEventListener('pointermove', function (event) {
    if (pressed) return;
    const first = !pendingMove;
    pendingMove = event;
    if (!first) return;
    requestAnimationFrame(function () {
      const { clientX, clientY } = /** @type {PointerEvent} */ (pendingMove);
      pendingMove = null;
      const target = hitAt(clientX, clientY);
      renderer.domElement.style.cursor = target ? 'pointer' : 'grab';
      showTip(target, clientX, clientY);
      setHovered(target);
    });
  });

  renderer.domElement.addEventListener('pointerleave', function () {
    tip.hidden = true;
    setHovered(null);
  });

  renderer.domElement.addEventListener('pointerdown', function (event) {
    pressed = { x: event.clientX, y: event.clientY, button: event.button };
    tip.hidden = true;
  });

  // A press the browser takes over, such as a touch turned into a scroll, ends here and never in
  // pointerup, and a press left open stops every hover card after it.
  renderer.domElement.addEventListener('pointercancel', function () {
    pressed = null;
  });

  renderer.domElement.addEventListener('pointerup', function (event) {
    const press = pressed;
    pressed = null;
    // The main button, or the middle one, which is how a link is opened in a new tab.
    if (!press || (press.button !== 0 && press.button !== 1)) return;
    if (Math.hypot(event.clientX - press.x, event.clientY - press.y) > CLICK_TOLERANCE) return;
    picking.click(hitAt(event.clientX, event.clientY), event);
  });

  renderer.domElement.addEventListener('dblclick', function (event) {
    if (picking.open) picking.open(hitAt(event.clientX, event.clientY), event);
  });

  /* ----------------------------------------------------------------------
   * The buttons on the stage
   * ------------------------------------------------------------------- */

  let showNames = false;
  /** @type {((shown: boolean) => void)[]} */
  const namesHandlers = [];

  function markNames() {
    const names = controlsBar.querySelector('[data-lens-labels]');
    if (!names) return;
    names.classList.toggle('active', showNames);
    names.setAttribute('aria-pressed', String(showNames));
  }

  controlsBar.addEventListener('click', function (event) {
    const clicked = /** @type {Element} */ (event.target);
    const view = clicked.closest('[data-lens-view]');
    if (view) return lookFrom(view.dataset.lensView || '');

    if (clicked.closest('[data-lens-labels]')) {
      showNames = !showNames;
      state.set('names', [showNames ? 'on' : 'off']);
      markNames();
      return namesHandlers.forEach((handler) => handler(showNames));
    }

    if (clicked.closest('[data-lens-fullscreen]')) {
      if (document.fullscreenElement) document.exitFullscreen();
      else if (element.requestFullscreen) element.requestFullscreen();
    }
  });

  document.addEventListener('fullscreenchange', function () {
    const icon = controlsBar.querySelector('[data-lens-fullscreen] .mdi');
    if (!icon) return;
    icon.classList.toggle('mdi-fullscreen', !document.fullscreenElement);
    icon.classList.toggle('mdi-fullscreen-exit', Boolean(document.fullscreenElement));
  });

  /* ----------------------------------------------------------------------
   * Size, and the first frame
   * ------------------------------------------------------------------- */

  // The camera the stage opens on, a preset `{ view }` or a stand `{ at }`, applied the first time it has a size.
  /** @type {{ view: string } | { at: number[] } | null} */
  let first = null;

  function resize() {
    const width = host.clientWidth;
    const height = host.clientHeight;
    // A stage that is hidden, such as the floor's while the 2D plan is on show, has no size;
    // it is framed the first time it has one.
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    labelRenderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    if (firstFrame === FIRST_FRAME.WAITING && first) {
      frameFirst(first);
    } else if (activeView && !tween) {
      // A preset fits the drawing to the stage, so it is fitted again when the stage changes shape.
      lookFrom(activeView, { animate: false });
    }
    requestRender();
  }

  /** @param {{ view: string } | { at: number[] }} opening */
  function frameFirst(opening) {
    if ('at' in opening) {
      camera.position.fromArray(opening.at, 0);
      controls.target.fromArray(opening.at, 3);
      controls.update();
      markView(null);
    } else {
      lookFrom(opening.view, { animate: false });
    }
    first = null;
    firstFrame = FIRST_FRAME.DONE;
  }

  /* The stage as a canvas, names included. Read in the task that draws the frame: the renderer
     keeps no copy of a frame once the browser has shown it. */
  function capture() {
    const width = host.clientWidth;
    const height = host.clientHeight;
    const scale = exporter.SCALE;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
    renderer.render(scene, camera);
    context.drawImage(renderer.domElement, 0, 0, canvas.width, canvas.height);
    exporter.drawLabels(context, labelRenderer.domElement, scale);
    return Promise.resolve({ canvas, width, height });
  }

  return {
    THREE,
    mergeGeometries,
    scene,
    camera,
    controls,
    requestRender,
    finishTexture,
    imageTexture,
    shade,
    setOpacity,
    label,
    roundedPath,
    setBounds,
    lookFrom,
    // Called after each frame is drawn and before its labels are, to decide which to show.
    beforeLabels: (hook) => beforeLabels.push(hook),
    onThemeChange: (handler) => themeHandlers.push(handler),
    showNames: () => showNames,
    onNames: (handler) => namesHandlers.push(handler),
    hovered: () => hovered,

    /* What the pointer can reach.
     *
     * `objects()` lists the meshes to test, `choose(hits)` turns the sorted hits into a target
     * or null, `describe(target)` gives the hover card as { title, lines, action }, `hover(target)` and
     * `click(target, event)` react, and `open(target, event)`, if given, answers a double click. */
    setPicking(options) {
      picking = options;
    },

    /* Uncover the stage, framed on `view`: `views` names each preset's direction. Names are
       shown from the start when `names` is true, unless the URL says otherwise. */
    start(viewDirections, view, { names = false } = {}) {
      views = Object.fromEntries(Object.entries(viewDirections).map(([name, v]) => [name, new THREE.Vector3(...v)]));
      first = cameraFromUrl(state.get(CAMERA_KEY)[0], views) || { view };
      const kept = state.get('names')[0];
      showNames = kept ? kept === 'on' : names;
      markNames();
      namesHandlers.forEach((handler) => handler(showNames));
      controlsBar.hidden = false;
      new ResizeObserver(resize).observe(host);
      resize();
      exporter.register(element, capture);
    },
  };
}
