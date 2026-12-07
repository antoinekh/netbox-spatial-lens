/*
 * A cabinet and the devices in it, as meshes.
 *
 * Shared by the rack's own view and by the floor's Devices view, so a rack looks the same
 * standing in its room as it does when you look inside it. Both draw from the same server
 * geometry (`scene.py`): a cabinet in its own millimetres, centred on its footprint with its
 * front towards +z, and each device's box inside it.
 *
 * Only the meshes are here. What a drawing does with them, selection, filters and names, is the
 * drawing's own.
 */

import { buildAtlas } from 'lens/atlas';
import { groupByMaterial } from 'lens/batch';
import { BOX_SIDE, boxIndices, boxSideOf, CABINET_FINISH, PICK_LAYER, textOn } from 'lens/stage3d';

/** @typedef {import('lens/stage3d').Stage} Stage */
/** @typedef {import('contracts/floor_devices').SceneDevice} SceneDevice */
/** @typedef {'front' | 'rear'} Side */

// The cabinet's frame, in millimetres.
const POST = 26;
const FOOT = 50;

/*
 * The frame of a cabinet: plinth, corner posts, roof frame, feet, glass side panels and the four
 * mounting rails. The roof is a frame and not a lid, so what leaves through it, and what is
 * inside, stays visible from above. Returns the solid materials, so a drawing can fade the
 * cabinet; the glass is already faint.
 *
 * The pieces of each material are merged into one mesh. A cabinet is some twenty boxes, and a
 * floor of eighty cabinets drawn one box at a time spent most of every frame on draw calls.
 */
/**
 * @param {Stage} stage
 * @param {import('three').Object3D} parent
 * @param {import('contracts/floor_devices').CabinetFrame} cabinet
 * @returns {{ materials: import('three').Material[] }}
 */
export function drawCabinet(stage, parent, cabinet) {
  const { THREE } = stage;
  const frame = new THREE.MeshStandardMaterial(CABINET_FINISH.frame);
  const rail = new THREE.MeshStandardMaterial(CABINET_FINISH.rail);
  const glass = new THREE.MeshStandardMaterial({
    color: 0xa9bccf,
    metalness: 0.1,
    roughness: 0.1,
    transparent: true,
    opacity: 0.035,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  /** @type {import('three').BufferGeometry[]} */
  const frameParts = [];
  /** @type {import('three').BufferGeometry[]} */
  const railParts = [];
  /** @type {import('three').BufferGeometry[]} */
  const glassParts = [];

  /**
   * @param {import('three').BufferGeometry[]} parts
   * @param {number} w
   * @param {number} h
   * @param {number} d
   * @param {number} x
   * @param {number} y
   * @param {number} z
   */
  function block(parts, w, h, d, x, y, z) {
    parts.push(new THREE.BoxGeometry(w, h, d).translate(x, y, z));
  }

  /**
   * @param {import('three').BufferGeometry[]} parts
   * @param {import('three').Material} material
   * @param {boolean} shadow
   */
  function merged(parts, material, shadow) {
    const mesh = new THREE.Mesh(stage.mergeGeometries(parts), material);
    parts.forEach((part) => part.dispose());
    mesh.castShadow = shadow;
    mesh.receiveShadow = shadow;
    parent.add(mesh);
    return mesh;
  }

  const { width, depth, height, plinth, interior, faceplate, frontRailZ, rearRailZ } = cabinet;
  const halfW = width / 2;
  const halfD = depth / 2;

  block(frameParts, width, plinth - 20, depth, 0, (plinth - 20) / 2 + 20, 0);
  [-1, 1].forEach(function (sx) {
    [-1, 1].forEach(function (sz) {
      block(frameParts, POST, height - 20, POST, sx * (halfW - POST / 2), (height + 20) / 2, sz * (halfD - POST / 2));
      block(frameParts, FOOT, 20, FOOT, sx * (halfW - 45), 10, sz * (halfD - 45));
    });
    block(frameParts, POST, POST, depth, sx * (halfW - POST / 2), height - POST / 2, 0);
  });
  [-1, 1].forEach(function (sz) {
    block(frameParts, width, POST, POST, 0, height - POST / 2, sz * (halfD - POST / 2));
  });

  [-1, 1].forEach(function (sx) {
    glassParts.push(
      new THREE.PlaneGeometry(depth - POST * 2, height - plinth - POST)
        .rotateY(Math.PI / 2)
        .translate(sx * (halfW - 2), (height + plinth - POST) / 2, 0)
    );
  });

  const railX = faceplate / 2 - 11;
  [frontRailZ + 1.5, rearRailZ - 1.5].forEach(function (z) {
    [-1, 1].forEach(function (sx) {
      block(railParts, 18, interior, 3, sx * railX, plinth + interior / 2, z);
    });
  });

  merged(frameParts, frame, true);
  merged(railParts, rail, false);
  merged(glassParts, glass, false).renderOrder = 2;

  return { materials: [frame, rail] };
}

/* A face with no image: the colouring, and the device's name on it, painted into `place` of a
   canvas at the proportions of a face `faceWidth` millimetres wide, so the letters are not stretched.
   The sizes are for a face 1024 pixels wide and scale with the place. */
/**
 * @param {Stage} stage
 * @param {CanvasRenderingContext2D} context
 * @param {{ x: number, y: number, width: number, height: number }} place
 * @param {string} text
 * @param {string} colour
 * @param {number} faceWidth
 */
function paintNameFace(stage, context, place, text, colour, faceWidth) {
  const { x, y, width, height } = place;
  const scale = width / 1024;

  const gradient = context.createLinearGradient(0, y, 0, y + height);
  gradient.addColorStop(0, colour);
  gradient.addColorStop(1, stage.shade(colour, -0.18));
  context.fillStyle = gradient;
  context.fillRect(x, y, width, height);

  // The ears, darker, so a colour face still reads as something bolted to rails.
  const ear = Math.round((22 / faceWidth) * width);
  context.fillStyle = 'rgba(0, 0, 0, .22)';
  context.fillRect(x, y, ear, height);
  context.fillRect(x + width - ear, y, ear, height);

  const size = Math.min(44 * scale, height * 0.5);
  context.font = `600 ${size}px system-ui, -apple-system, "Segoe UI", sans-serif`;
  context.fillStyle = textOn(colour);
  context.textBaseline = 'middle';
  context.fillText(text, x + ear + 24 * scale, y + height / 2, width - 2 * ear - 48 * scale);
}

/* A device's own name face, for a drawing close enough to read it: one canvas per face. */
/**
 * @param {Stage} stage
 * @param {string} text
 * @param {string} colour
 * @param {number} width
 * @param {number} height
 */
function nameTexture(stage, text, colour, width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = 1024;
  canvas.height = Math.max(64, Math.round((canvas.width * height) / width));
  const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
  paintNameFace(stage, context, { x: 0, y: 0, width: canvas.width, height: canvas.height }, text, colour, width);
  return stage.finishTexture(new stage.THREE.CanvasTexture(canvas));
}

// The four sides of a device's chassis, one material, and its front and its back, which wear its faces.
const CHASSIS_SIDES = [BOX_SIDE.PLUS_X, BOX_SIDE.MINUS_X, BOX_SIDE.PLUS_Y, BOX_SIDE.MINUS_Y];

/* A device's box, shared by every device of the same size on a stage. Three groups rather than
   BoxGeometry's six: the four sides of the chassis are one material, and six groups made each
   device six draw calls, twelve with its shadow. */
/** @type {WeakMap<Stage, Map<string, import('three').BoxGeometry>>} */
const deviceBoxes = new WeakMap();

/**
 * @param {Stage} stage
 * @param {number} w
 * @param {number} h
 * @param {number} d
 * @returns {import('three').BoxGeometry}
 */
function deviceBox(stage, w, h, d) {
  if (!deviceBoxes.has(stage)) deviceBoxes.set(stage, new Map());
  const boxes = /** @type {Map<string, import('three').BoxGeometry>} */ (deviceBoxes.get(stage));
  const key = `${w} ${h} ${d}`;
  if (!boxes.has(key)) {
    const geometry = new stage.THREE.BoxGeometry(w, h, d);
    const index = /** @type {import('three').BufferAttribute} */ (geometry.index).array;
    geometry.setIndex([...boxIndices(index, CHASSIS_SIDES), ...boxIndices(index, [BOX_SIDE.PLUS_Z, BOX_SIDE.MINUS_Z])]);
    geometry.clearGroups();
    geometry.addGroup(0, 24, 0);
    geometry.addGroup(24, 6, 1);
    geometry.addGroup(30, 6, 2);
    boxes.set(key, geometry);
  }
  return /** @type {import('three').BoxGeometry} */ (boxes.get(key));
}

/**
 * @param {Stage} stage
 * @param {import('three').Texture | null} [map]
 */
function faceMaterial(stage, map = null) {
  return new stage.THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.15, map });
}

/* The chassis material, for a drawing that shares one between many devices. */
/** @param {Stage} stage */
export function chassisMaterial(stage) {
  return new stage.THREE.MeshStandardMaterial(CABINET_FINISH.chassis);
}

// What the faces of a device wear: its device type images, or the colouring with its name.
// The names are the values of the rack's mode buttons.
export const FACE = Object.freeze({ IMAGES: 'images', COLOUR: 'colour' });
/** @typedef {typeof FACE[keyof typeof FACE]} Face */

/** @type {readonly Side[]} */
const SIDES = Object.freeze(['front', 'rear']);

/*
 * One device: a box whose front and rear faces wear its device type images, and the colouring
 * with its name where an image is missing. The mesh is pickable.
 *
 * Returns { device, mesh, faces, body, normal, hasImage(), paint() }. `faceMode()` is asked at
 * every paint: `FACE.IMAGES` shows the images where they have loaded, `FACE.COLOUR` the colouring
 * on both faces. The images load in the background, once per image across the whole stage, and repaint the device
 * when they arrive; `onPaint`, if given, is called after every repaint. A face waiting for its
 * image shows the plain colouring, and the name is only drawn for a face that has no image to
 * show, because a canvas per device is the largest thing on the stage and most are never seen.
 *
 * `body` shares one chassis material between devices, and `castShadow: false` leaves the shadow
 * to the cabinet: a drawing of a whole room uses both, a single rack neither.
 */
/**
 * @param {Stage} stage
 * @param {import('three').Object3D} parent
 * @param {SceneDevice} device
 * @param {{ onPaint?: (() => void) | null, body?: import('three').Material | null, castShadow?: boolean, faceMode?: () => Face }} [options]
 */
export function drawDevice(
  stage,
  parent,
  device,
  { onPaint = null, body = null, castShadow = true, faceMode = () => FACE.IMAGES } = {}
) {
  const { THREE } = stage;
  const [x, y, z, w, h, d] = device.box;
  const faces = { front: faceMaterial(stage), rear: faceMaterial(stage) };
  const chassis = body || chassisMaterial(stage);
  // A device mounted on the rear shows its own front at the back of the cabinet.
  const plusZ = device.facing === 'rear' ? faces.rear : faces.front;
  const minusZ = device.facing === 'rear' ? faces.front : faces.rear;
  const mesh = new THREE.Mesh(deviceBox(stage, w, h, d), [chassis, plusZ, minusZ]);
  mesh.position.set(x, y, z);
  mesh.castShadow = castShadow;
  mesh.receiveShadow = true;
  mesh.layers.enable(PICK_LAYER);
  parent.add(mesh);

  /** @type {import('three').Texture | null} */
  let colourFace = null;
  /** @type {Partial<Record<Side, import('three').Texture | null>>} */
  const images = {};
  const pending = { front: Boolean(device.images.front), rear: Boolean(device.images.rear) };
  function paint() {
    const mode = faceMode();
    SIDES.forEach(function (side) {
      const material = faces[side];
      if (mode === FACE.IMAGES && images[side]) {
        material.map = images[side];
        material.color.set(0xffffff);
      } else if (mode === FACE.IMAGES && pending[side]) {
        material.map = null;
        material.color.set(device.colour);
      } else {
        colourFace = colourFace || nameTexture(stage, device.label, device.colour, w, h);
        material.map = colourFace;
        material.color.set(0xffffff);
      }
      material.needsUpdate = true;
    });
    if (onPaint) onPaint();
  }

  paint();
  SIDES.forEach(function (side) {
    const url = device.images[side];
    if (!url) return;
    stage.imageTexture(url).then(function (texture) {
      pending[side] = false;
      images[side] = texture;
      paint();
      stage.requestRender();
    });
  });

  return {
    device,
    mesh,
    faces,
    body: chassis,
    // The side of the box the device's own front is on.
    normal: new THREE.Vector3(0, 0, device.facing === 'rear' ? -1 : 1),
    hasImage: () => Boolean(images.front || images.rear),
    paint,
  };
}

// A name face in a room's atlas, in pixels: a quarter of a single rack's, as a room is seen from
// further off. The pages are 2048 square, the largest every WebGL 2 device takes.
const ROOM_FACE_WIDTH = 256;
const ROOM_PAGE = 2048;
const ROOM_PADDING = 2;
// Images that arrive this close together, in milliseconds, redraw their racks once.
const IMAGE_GATHER_MS = 100;
const WHOLE = /** @type {[number, number, number, number]} */ ([0, 0, 1, 1]);

/**
 * @typedef {{ texture: import('three').Texture, uv: [number, number, number, number] }} DeviceFace
 * @typedef {(device: SceneDevice, side: Side) => DeviceFace} FaceOf
 * @typedef {{ faceOf: FaceOf, onImages: (listener: (urls: Set<string>) => void) => void }} RoomFaces
 */

/**
 * What each side of a room's devices wears: its device type image once it has arrived, and until
 * then, or when there is none or it fails, the colouring and the name, from one atlas for the
 * whole room.
 *
 * Every device has a name face from the start, so the room draws at once and no image holds it
 * back; `onImages` hears the images that arrived since it last spoke, to redraw what wears them.
 * @param {Stage} stage
 * @param {SceneDevice[]} devices
 * @returns {RoomFaces}
 */
export function roomFaces(stage, devices) {
  /** @type {Map<string, import('three').Texture>} */
  const images = new Map();
  /** @type {Set<string>} */
  const arrived = new Set();
  /** @type {((urls: Set<string>) => void)[]} */
  const listeners = [];
  /** @type {ReturnType<typeof setTimeout> | null} */
  let gathering = null;

  function announce() {
    gathering = null;
    const urls = new Set(arrived);
    arrived.clear();
    listeners.forEach((listener) => listener(urls));
  }

  const urls = new Set(devices.flatMap((device) => [device.images.front, device.images.rear]).filter(Boolean));
  urls.forEach(function (url) {
    stage.imageTexture(url).then(function (texture) {
      if (!texture) return;
      images.set(url, texture);
      arrived.add(url);
      if (!gathering) gathering = setTimeout(announce, IMAGE_GATHER_MS);
    });
  });

  const atlas = buildAtlas(
    devices.map(function (device) {
      const [, , , width, height] = device.box;
      // At the proportions of the device's front, shrunk whole when a tall, narrow one would not fit a page.
      const tall = Math.max(16, Math.round((ROOM_FACE_WIDTH * height) / width));
      const fit = Math.min(1, (ROOM_PAGE - 2 * ROOM_PADDING) / tall);
      return {
        width: Math.floor(ROOM_FACE_WIDTH * fit),
        height: Math.floor(tall * fit),
        paint: (context, place) => paintNameFace(stage, context, place, device.label, device.colour, width),
      };
    }),
    {
      pageWidth: ROOM_PAGE,
      pageHeight: ROOM_PAGE,
      padding: ROOM_PADDING,
      texture: (canvas) => stage.finishTexture(new stage.THREE.CanvasTexture(canvas)),
    }
  );
  const nameIndex = new Map(devices.map((device, index) => [device, index]));
  return {
    faceOf(device, side) {
      const image = images.get(device.images[side]);
      return image ? { texture: image, uv: WHOLE } : atlas.face(/** @type {number} */ (nameIndex.get(device)));
    },
    onImages: (listener) => listeners.push(listener),
  };
}

/**
 * A rack's devices as one mesh, for a drawing of a whole room: one draw for their chassis and one
 * per texture their faces wear, as a draw costs the same for one device as for forty. The materials are
 * the rack's own, so the drawing fades a rack's devices with it. The mesh is pickable, and
 * `deviceAt` names the device a hit triangle belongs to. The shadow is left to the cabinet.
 * @param {Stage} stage
 * @param {import('three').Object3D} parent
 * @param {SceneDevice[]} devices
 * @param {FaceOf} faceOf
 * @param {{ body: import('three').Material }} options
 * @returns {{ mesh: import('three').Mesh, materials: import('three').Material[], deviceAt: (faceIndex: number) => number }}
 */
export function drawDeviceBatch(stage, parent, devices, faceOf, { body }) {
  const { THREE } = stage;
  /** @type {number[]} */
  const positions = [];
  /** @type {number[]} */
  const normals = [];
  /** @type {number[]} */
  const uvs = [];
  /** @type {{ owner: number, material: import('three').Material, indices: number[] }[]} */
  const pieces = [];
  /** @type {Map<import('three').Texture, import('three').MeshStandardMaterial>} */
  const faceMaterials = new Map();

  /** @param {import('three').Texture} texture */
  function materialOf(texture) {
    if (!faceMaterials.has(texture)) faceMaterials.set(texture, faceMaterial(stage, texture));
    return /** @type {import('three').MeshStandardMaterial} */ (faceMaterials.get(texture));
  }

  devices.forEach(function (device, owner) {
    const [x, y, z, w, h, d] = device.box;
    const box = deviceBox(stage, w, h, d);
    // A device mounted on the rear shows its own front at the back of the cabinet.
    const rear = device.facing === 'rear';
    const plusZ = faceOf(device, rear ? 'rear' : 'front');
    const minusZ = faceOf(device, rear ? 'front' : 'rear');
    const base = positions.length / 3;
    const { position, normal, uv } = box.attributes;
    for (let vertex = 0; vertex < position.count; vertex++) {
      positions.push(position.getX(vertex) + x, position.getY(vertex) + y, position.getZ(vertex) + z);
      normals.push(normal.getX(vertex), normal.getY(vertex), normal.getZ(vertex));
      let rect = WHOLE;
      if (boxSideOf(vertex) === BOX_SIDE.MINUS_Z) rect = minusZ.uv;
      else if (boxSideOf(vertex) === BOX_SIDE.PLUS_Z) rect = plusZ.uv;
      const [u0, v0, u1, v1] = rect;
      uvs.push(u0 + uv.getX(vertex) * (u1 - u0), v0 + uv.getY(vertex) * (v1 - v0));
    }
    const index = Array.from(/** @type {import('three').BufferAttribute} */ (box.index).array, (at) => at + base);
    pieces.push(
      { owner, material: body, indices: index.slice(0, 24) },
      { owner, material: materialOf(plusZ.texture), indices: index.slice(24, 30) },
      { owner, material: materialOf(minusZ.texture), indices: index.slice(30, 36) }
    );
  });

  const { materials, indices, groups, owners } = groupByMaterial(pieces);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  groups.forEach(({ start, count, materialIndex }) => geometry.addGroup(start, count, materialIndex));

  // A rack with no devices still has its chassis material, which the drawing fades with the rack.
  const drawn = materials.length ? materials : [body];
  const mesh = new THREE.Mesh(geometry, drawn);
  mesh.receiveShadow = true;
  mesh.layers.enable(PICK_LAYER);
  parent.add(mesh);
  return { mesh, materials: drawn, deviceAt: (faceIndex) => owners[faceIndex] };
}
