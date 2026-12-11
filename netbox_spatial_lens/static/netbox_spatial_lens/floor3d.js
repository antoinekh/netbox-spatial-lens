/*
 * The floor in 3D.
 *
 * Drawn from the scene the server built (`floor_scene.py`): the room's floor with its metre
 * grid, every rack a cabinet standing where the plan puts it, coloured by the floor's colouring
 * with its roof in the same colour so the room reads like the plan from above, and the cabling
 * between racks and off the floor as tubes over their tops.
 *
 * Two ways to show a rack: a solid cabinet coloured by the floor's colouring, or the open cabinet
 * with its real devices in it, the way the rack's own view draws them. The devices are fetched
 * the first time the reader asks for them, since a floor of fifty racks is a thousand devices.
 *
 * Everything else on the page is the plan's: the legend, the finders, the find box and the
 * table narrow the plan's racks with classes, and this reads the same picks to fade its own.
 * `plan.js` owns the switch between the two views, and is told here when 3D cannot be drawn.
 */

import { chassisMaterial, drawCabinet, drawDeviceBatch, roomFaces } from 'lens/cabinet3d';
import { cardLines } from 'lens/cards';
import { EVENTS, follow, isDark, requiredElement } from 'lens/core';
import { AREA, CABLE, DEVICE, RACK } from 'lens/kinds';
import { BOX_SIDE, boxIndices, CABINET_FINISH, openStage, PICK_LAYER } from 'lens/stage3d';

/**
 * What the floor page hands its 3D room.
 * @typedef {object} Floor3dParts
 * @property {Element} element The stage's container, `[data-lens-3d]`.
 * @property {import('lens/state').ViewState} state
 * @property {import('lens/plan').FloorPlan} plan
 * @property {import('lens/legend').Legends} legend
 * @property {import('lens/finder').Finders} finder
 * @property {import('lens/export').Exporter} exporter
 */

/**
 * A rack's devices as one mesh, kept so that it can be drawn again when their images arrive.
 * @typedef {ReturnType<typeof drawDeviceBatch>} DeviceBatch
 */

/**
 * A rack as the room draws it: its cabinet for the Cabinets view, and its open cabinet and devices
 * for the Devices view, which `detailMaterials` and the materials of `devices` fade with it.
 * @typedef {object} RackView
 * @property {import('contracts/floor3d_config').FloorRack} rack
 * @property {import('lens/kinds').RackItem} item The rack as its kind reads it, for its card and the find box.
 * @property {import('three').Mesh} mesh
 * @property {import('three').Material[]} materials
 * @property {import('three').LineSegments<import('three').EdgesGeometry, import('three').LineBasicMaterial>} outline
 * @property {import('three/addons/renderers/CSS2DRenderer.js').CSS2DObject} name
 * @property {import('three').Group} solid
 * @property {import('three').Group} detail
 * @property {import('three').Material[]} detailMaterials
 * @property {DeviceBatch | null} devices
 */

/**
 * A cable run between two racks, or an exit that leaves the floor from one.
 * @typedef {object} CablingView
 * @property {import('contracts/floor3d_config').FloorRun} [run]
 * @property {import('contracts/floor3d_config').FloorExit} [exit]
 * @property {import('three').MeshStandardMaterial} material
 * @property {import('three/addons/renderers/CSS2DRenderer.js').CSS2DObject} [name]
 * @property {import('three').Mesh[]} meshes
 * @property {import('three').Mesh[]} pickables
 * @property {number[]} rackIds
 */

/**
 * A location laid flat on the floor, lit under the pointer and faded by the find box as on the plan.
 * @typedef {object} AreaView
 * @property {import('contracts/floor3d_config').FloorArea} area
 * @property {import('lens/kinds').AreaItem} item The area as its kind reads it, for its card and the find box.
 * @property {import('three').Mesh} mesh
 * @property {import('three').MeshBasicMaterial} material
 * @property {import('three').LineBasicMaterial} outlineMaterial
 * @property {number} resting Its opacity while nothing asks about it.
 */

// Opacity of a rack left out by a filter.
const FILTERED_OPACITY = 0.3;
// A run nobody is asking about: enough to show where the cabling is dense, not a mesh over the room.
const RESTING_RUN_OPACITY = 0.15;
// How far a door stands off its cabinet, in millimetres: far enough to stay in front of it at
// room scale.
const DOOR_OFFSET = 6;
// How far a run of cabling to the wall is rounded at its corners, in millimetres.
const CORNER_RADIUS = 120;
// Cabling is thin at room scale, so it is picked by a tube at least this thick.
const MIN_PICK_RADIUS = 60;
// An area's opacity at rest and under the pointer, as on the plan: faint, so the drawing under it still reads.
const AREA_OPACITY = 0.16;
const AREA_LIT_OPACITY = 0.6;
// A coloured area rests fuller, and one the colouring has no reading for fainter in its grey, as on the plan.
const AREA_COLOURED_OPACITY = 0.45;
const AREA_NO_DATA_OPACITY = 0.12;
// The outline of a room with no data is dashed half a rack wide, in millimetres, since finer dashes on a line one pixel thin blur into a solid one at room scale.
const AREA_DASH = 300;
const AREA_GAP = 200;

const VIEWS = {
  top: [0, 1, 0.02],
  angle: [0.45, 0.8, 1],
  // Low, from the wall the plan draws at its foot, so left and right stay where the plan has them.
  side: [0, 0.28, 1],
};

/**
 * @param {import('lens/stage3d').Stage} stage
 * @param {import('contracts/floor3d_config').Floor3DConfig} config
 * @param {Floor3dParts} parts
 */
function build(stage, config, { element, state, plan, legend, finder }) {
  const { THREE, scene } = stage;
  const { room, racks, runs, exits, layers, areas } = config.scene;
  const colours = config.colours;
  const highlight = new THREE.Color();

  /* ----------------------------------------------------------------------
   * The room
   * ------------------------------------------------------------------- */

  const slabMaterial = new THREE.MeshStandardMaterial({ roughness: 0.9, metalness: 0 });
  const slab = new THREE.Mesh(new THREE.BoxGeometry(room.width, 20, room.depth), slabMaterial);
  slab.position.set(room.width / 2, -10, room.depth / 2);
  slab.receiveShadow = true;
  scene.add(slab);

  /* The background layers of the plan, flat on the floor and under the grid, each at the place,
     size, turn and opacity the 2D plan gives it and stacked in the same order. Without them
     the room in 3D stood on a bare grid and the drawing was only to be seen in 2D. A layer
     whose image cannot be loaded is left out: the room is still the room.

     A sheet lies less than a millimetre above the slab, which is less than the depth buffer can
     tell apart from across the room. So it is drawn pulled a little towards the camera and
     leaves no depth behind: it always covers the slab, and never the grid or a cabinet. */
  layers.forEach(function (layer, index) {
    stage.imageTexture(layer.source).then(function (texture) {
      if (!texture) return;
      const material = new THREE.MeshBasicMaterial({
        map: texture,
        transparent: true,
        opacity: layer.opacity,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -2,
        polygonOffsetUnits: -2,
        toneMapped: false,
      });
      const sheet = new THREE.Mesh(new THREE.PlaneGeometry(layer.width, layer.height), material);
      // Laid flat, the sheet's own z axis points up, so a turn about it is a turn on the floor.
      // The plan counts degrees clockwise, which seen from above is the negative direction.
      sheet.rotation.set(-Math.PI / 2, 0, (-layer.rotation * Math.PI) / 180);
      sheet.position.set(layer.x + layer.width / 2, 0.4 + index * 0.05, layer.y + layer.height / 2);
      // Each sheet has its own place in the drawing order, the plan's, and all of them come
      // before the rest of the room. A sheet leaves no depth behind, so without this the one
      // whose centre is farther from the camera would be drawn first, and two layers that
      // overlap would change places as the camera turns.
      sheet.renderOrder = index - layers.length;
      scene.add(sheet);
      stage.requestRender();
    });
  });

  /* The locations on the floor, flat over the background; drawn without depth, so they never hide a cabinet. */
  const areaViews = areas.map(
    /** @returns {AreaView} */
    function (area) {
      // Drawn upright and laid down, so the room's depth runs the other way.
      const shape = new THREE.Shape(area.points.map(([x, z]) => new THREE.Vector2(x, -z)));
      // An area no reading fills wears the highlight, which paintRoom keeps in step with the theme.
      const colour = area.fill ? new THREE.Color(area.fill) : highlight;
      const resting = !area.faint ? AREA_COLOURED_OPACITY : area.fill ? AREA_NO_DATA_OPACITY : AREA_OPACITY;
      const material = new THREE.MeshBasicMaterial({
        color: colour,
        transparent: true,
        opacity: resting,
        side: THREE.DoubleSide,
        depthWrite: false,
        polygonOffset: true,
        polygonOffsetFactor: -3,
        polygonOffsetUnits: -3,
        toneMapped: false,
      });
      const mesh = new THREE.Mesh(new THREE.ShapeGeometry(shape), material);
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.y = 0.6;
      mesh.layers.enable(PICK_LAYER);
      scene.add(mesh);
      const line = { color: area.outline ? new THREE.Color(area.outline) : highlight, transparent: true, opacity: 0.8 };
      const outlineMaterial = area.dashed
        ? new THREE.LineDashedMaterial({ ...line, dashSize: AREA_DASH, gapSize: AREA_GAP })
        : new THREE.LineBasicMaterial(line);
      // Closed by hand rather than as a loop, whose last side runs from the full length back to nought and crowds its dashes.
      const corners = area.points.map(([x, z]) => new THREE.Vector3(x, 1.5, z));
      const outline = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([...corners, corners[0]]),
        outlineMaterial
      );
      if (area.dashed) outline.computeLineDistances();
      scene.add(outline);
      // No name tag: among racks 2 m tall it lands on them from every side, and the card names the area.
      const view = { area, item: AREA.fromScene(area), mesh, material, outlineMaterial, resting };
      mesh.userData.area = view;
      return view;
    }
  );

  // The grid, ruled in the step the plan's scale is labelled in, so a square is a square
  // somebody can pace out.
  const gridPoints = [];
  for (let x = room.step; x < room.width; x += room.step) gridPoints.push(x, 1, 0, x, 1, room.depth);
  for (let z = room.step; z < room.depth; z += room.step) gridPoints.push(0, 1, z, room.width, 1, z);
  const gridGeometry = new THREE.BufferGeometry();
  gridGeometry.setAttribute('position', new THREE.Float32BufferAttribute(gridPoints, 3));
  const gridMaterial = new THREE.LineBasicMaterial({ transparent: true });
  scene.add(new THREE.LineSegments(gridGeometry, gridMaterial));

  const edgeMaterial = new THREE.LineBasicMaterial({ transparent: true });
  const edge = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.BoxGeometry(room.width, 20, room.depth)),
    edgeMaterial
  );
  edge.position.copy(slab.position);
  scene.add(edge);

  /* The scale along the two edges the plan labels, in metres. Painted flat on the floor rather
     than as page elements, so a cabinet standing in front of a number hides it the way it would
     hide a mark on a real floor, instead of the number printing across the cabinet. */
  const markSize = Math.min(room.step * 0.3, 400);
  const marks = [];
  for (let x = 0; x <= room.width + 1; x += room.step) marks.push([x, -markSize, Math.round(x / 1000)]);
  for (let z = room.step; z <= room.depth + 1; z += room.step) marks.push([-markSize, z, Math.round(z / 1000)]);

  /** @param {number} text */
  function markTexture(text) {
    const canvas = document.createElement('canvas');
    canvas.width = 128;
    canvas.height = 128;
    const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
    context.fillStyle = isDark() ? 'rgba(229, 231, 235, .8)' : 'rgba(33, 37, 41, .75)';
    context.font = '600 72px system-ui, -apple-system, "Segoe UI", sans-serif';
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillText(String(text), 64, 64);
    return stage.finishTexture(new THREE.CanvasTexture(canvas));
  }

  const markMaterials = marks.map(function ([x, z, text]) {
    const material = new THREE.MeshBasicMaterial({ map: markTexture(text), transparent: true, depthWrite: false });
    const mark = new THREE.Mesh(new THREE.PlaneGeometry(markSize, markSize), material);
    mark.rotation.x = -Math.PI / 2;
    mark.position.set(x, 2, z);
    scene.add(mark);
    return { material, text };
  });

  function paintRoom() {
    markMaterials.forEach(function (mark) {
      if (mark.material.map) mark.material.map.dispose();
      mark.material.map = markTexture(mark.text);
    });
    slabMaterial.color.set(isDark() ? 0x1f242b : 0xe9ecf0);
    gridMaterial.color.set(isDark() ? 0xe5e7eb : 0x212529);
    gridMaterial.opacity = isDark() ? 0.1 : 0.12;
    edgeMaterial.color.set(isDark() ? 0xe5e7eb : 0x212529);
    edgeMaterial.opacity = 0.35;
    highlight.set(isDark() ? colours.highlightDark : colours.highlight);
    rackViews.forEach((view) => view.outline.material.color.copy(highlight));
    areaViews.forEach(function (view) {
      if (!view.area.fill) view.material.color.copy(highlight);
      if (!view.area.outline) view.outlineMaterial.color.copy(highlight);
    });
  }

  /* ----------------------------------------------------------------------
   * Racks
   * ------------------------------------------------------------------- */

  /**
   * @param {import('contracts/floor3d_config').FloorRack} rack
   * @returns {RackView}
   */
  function rackView(rack) {
    const group = new THREE.Group();
    group.position.set(rack.x, 0, rack.z);
    group.rotation.y = rack.rotation;
    scene.add(group);
    // The cabinet as a solid, for the Cabinets view.
    const solid = new THREE.Group();
    group.add(solid);
    // The open cabinet and its devices, for the Devices view. Turned half round, because the
    // rack's own geometry has its front towards +z and the plan puts a rack's front on -z.
    const detail = new THREE.Group();
    detail.rotation.y = Math.PI;
    detail.visible = false;
    group.add(detail);

    const { width: w, depth: d, height: h } = rack;
    const colour = new THREE.Color(rack.colour || '#8a8f98');

    // The cabinet, in the rack view's finish, with its roof in the colouring: from above, the
    // room reads like the plan.
    const body = new THREE.MeshStandardMaterial(CABINET_FINISH.frame);
    const roof = new THREE.MeshStandardMaterial({ color: colour, metalness: 0.1, roughness: 0.6 });
    const box = new THREE.BoxGeometry(w, h, d);
    // The roof last, so the cabinet is two draws, one a material.
    const index = /** @type {import('three').BufferAttribute} */ (box.index).array;
    box.setIndex(
      boxIndices(index, [
        BOX_SIDE.PLUS_X,
        BOX_SIDE.MINUS_X,
        BOX_SIDE.MINUS_Y,
        BOX_SIDE.PLUS_Z,
        BOX_SIDE.MINUS_Z,
        BOX_SIDE.PLUS_Y,
      ])
    );
    box.clearGroups();
    box.addGroup(0, 30, 0);
    box.addGroup(30, 6, 1);
    const mesh = new THREE.Mesh(box, [body, roof]);
    mesh.position.y = h / 2;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.layers.enable(PICK_LAYER);
    solid.add(mesh);

    // A door front and rear, the front on the -z face the plan draws its front bar on. A
    // colouring that measures a quantity fills each from the bottom to the reading, so the
    // reading is there whichever side of the rack you look at; any other colouring fills it whole.
    const doorHeight = h - 140;
    const doorWidth = w - 40;
    const empty = new THREE.MeshStandardMaterial(CABINET_FINISH.door);
    const filled = new THREE.MeshStandardMaterial({ color: colour, metalness: 0.1, roughness: 0.55 });
    const materials = [body, roof, empty, filled];
    const fraction = rack.fraction === null ? 1 : Math.max(0, Math.min(1, rack.fraction));
    const fillHeight = fraction * doorHeight;
    // The front and the rear panels of each material are one mesh, one draw.
    /** @type {[import('three').Material, number, number][]} */ ([
      [filled, fillHeight, 100 + fillHeight / 2],
      [empty, doorHeight - fillHeight, 100 + fillHeight + (doorHeight - fillHeight) / 2],
    ]).forEach(function ([material, height, y]) {
      if (height <= 0) return;
      const panels = [
        [-d / 2 - DOOR_OFFSET, Math.PI],
        [d / 2 + DOOR_OFFSET, 0],
      ].map(([z, turn]) => new THREE.PlaneGeometry(doorWidth, height).rotateY(turn).translate(0, y, z));
      solid.add(new THREE.Mesh(stage.mergeGeometries(panels), material));
      panels.forEach((panel) => panel.dispose());
    });

    // Drawn only while lit: a line at no opacity still costs its draw.
    const outline = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.BoxGeometry(w + 8, h + 8, d + 8)),
      new THREE.LineBasicMaterial()
    );
    outline.position.y = h / 2;
    outline.visible = false;
    group.add(outline);

    const name = stage.label(rack.gauge ? `${rack.name} · ${rack.gauge}` : rack.name, 'lens-3d__name', {
      spaced: true,
    });
    name.position.set(rack.x, h + 60, rack.z);
    name.center.set(0.5, 1);
    scene.add(name);

    // The colouring stays on the roof when the devices are shown, so the room still reads like
    // the plan from above.
    const cap = new THREE.Mesh(new THREE.PlaneGeometry(w - 52, d - 52), roof);
    cap.rotation.x = -Math.PI / 2;
    cap.position.y = h - 13;
    detail.add(cap);

    const item = RACK.fromScene(rack);
    /** @type {RackView} */
    const view = { rack, item, mesh, materials, outline, name, solid, detail, detailMaterials: [], devices: null };
    mesh.userData.rack = view;
    return view;
  }

  const rackViews = racks.map(rackView);

  /* ----------------------------------------------------------------------
   * Devices
   * ------------------------------------------------------------------- */

  const rackSwitch = requiredElement(element, '[data-lens-3d-controls]');
  // What each rack shows: its cabinet, or the devices inside it, which are fetched once, on
  // first use. The names are the values of the switch's buttons.
  const DISPLAY = Object.freeze({ CABINETS: 'cabinets', DEVICES: 'devices' });
  let display = state.get('racks')[0] === DISPLAY.DEVICES ? DISPLAY.DEVICES : DISPLAY.CABINETS;
  /** @type {Promise<void> | null} */
  let devicesLoaded = null;

  /**
   * Draw a rack's devices, in place of the batch they wore before, which goes with its own materials.
   * @param {RackView} view
   * @param {import('three').Object3D} parent
   * @param {import('contracts/floor_devices').SceneDevice[]} devices
   * @param {import('lens/cabinet3d').FaceOf} faceOf
   * @param {import('three').Material} body
   * @param {{ box: { device: import('contracts/floor_devices').SceneDevice }, rack: RackView }[]} targets
   */
  function drawDevices(view, parent, devices, faceOf, body, targets) {
    const before = view.devices;
    const batch = drawDeviceBatch(stage, parent, devices, faceOf, { body });
    batch.mesh.userData.targetAt = (/** @type {number} */ faceIndex) => targets[batch.deviceAt(faceIndex)];
    view.devices = batch;
    if (!before) return;
    before.mesh.removeFromParent();
    before.mesh.geometry.dispose();
    before.materials.filter((material) => material !== body).forEach((material) => material.dispose());
  }

  /* Fetch every rack's devices, once, and build them into each rack's open cabinet. */
  function loadDevices() {
    if (!devicesLoaded) {
      const byId = new Map(rackViews.map((view) => [view.rack.id, view]));
      devicesLoaded = fetch(config.devicesUrl, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
        .then(function (response) {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          return /** @type {Promise<import('contracts/floor_devices').FloorDevices>} */ (response.json());
        })
        .then(function (data) {
          const entries = data.racks.filter((entry) => byId.has(entry.id));
          const faces = roomFaces(
            stage,
            entries.flatMap((entry) => entry.devices)
          );
          // Every rack is built before any is shown, so a load that fails part way leaves none to draw twice on a retry.
          const built = entries.map(function (entry) {
            const view = /** @type {RackView} */ (byId.get(entry.id));
            const group = new THREE.Group();
            const body = chassisMaterial(stage);
            // One target a device, kept, because the stage tells a new hover from the same one by identity.
            const targets = entry.devices.map((device) => ({ box: { device }, rack: view }));
            const cabinet = drawCabinet(stage, group, entry.cabinet);
            drawDevices(view, group, entry.devices, faces.faceOf, body, targets);
            return { entry, view, group, body, targets, cabinet };
          });
          built.forEach(function ({ view, group, cabinet }) {
            view.detail.add(group);
            view.detailMaterials.push(...cabinet.materials);
          });
          faces.onImages(function (urls) {
            built
              .filter(({ entry }) =>
                entry.devices.some((device) => urls.has(device.images.front) || urls.has(device.images.rear))
              )
              .forEach(({ entry, view, group, body, targets }) =>
                drawDevices(view, group, entry.devices, faces.faceOf, body, targets)
              );
            apply();
          });
        });
    }
    return devicesLoaded;
  }

  function markRacks() {
    rackSwitch.querySelectorAll('[data-lens-rack-display]').forEach(function (button) {
      const on = button.dataset.lensRackDisplay === display;
      button.classList.toggle('active', on);
      button.setAttribute('aria-pressed', String(on));
    });
  }

  function showRacks() {
    rackViews.forEach(function (view) {
      view.solid.visible = display === DISPLAY.CABINETS;
      view.detail.visible = display === DISPLAY.DEVICES;
    });
    markRacks();
    apply();
  }

  /* The only writer of `display`. Devices show once they have loaded, and a failed load goes
     back to the cabinets. */
  /** @param {typeof DISPLAY[keyof typeof DISPLAY]} next */
  function setDisplay(next) {
    display = next;
    state.set('racks', next === DISPLAY.DEVICES ? [DISPLAY.DEVICES] : []);
    if (next === DISPLAY.CABINETS) return showRacks();
    const button = /** @type {HTMLButtonElement} */ (
      requiredElement(rackSwitch, `[data-lens-rack-display="${DISPLAY.DEVICES}"]`)
    );
    button.disabled = true;
    loadDevices()
      .then(function () {
        button.removeAttribute('title');
        showRacks();
      })
      .catch(function (/** @type {unknown} */ error) {
        console.warn('netbox-spatial-lens could not load the devices:', error);
        devicesLoaded = null;
        button.title = 'The devices could not be loaded. The browser console has the detail.';
        setDisplay(DISPLAY.CABINETS);
      })
      .finally(() => (button.disabled = false));
  }

  rackSwitch.addEventListener('click', function (event) {
    const button = /** @type {HTMLElement | null} */ (
      /** @type {Element} */ (event.target).closest('[data-lens-rack-display]')
    );
    const next = button?.dataset.lensRackDisplay;
    if (next === DISPLAY.CABINETS || next === DISPLAY.DEVICES) setDisplay(next);
  });

  /* ----------------------------------------------------------------------
   * Cabling
   * ------------------------------------------------------------------- */

  const pickMaterial = new THREE.MeshBasicMaterial();

  /**
   * @param {import('three').Curve<import('three').Vector3>} path
   * @param {number} radius
   * @param {string} colour
   */
  function tube(path, radius, colour) {
    const material = new THREE.MeshStandardMaterial({
      color: new THREE.Color(colour),
      emissive: new THREE.Color(colour),
      emissiveIntensity: 0,
      roughness: 0.5,
      metalness: 0.05,
    });
    const segments = Math.max(32, Math.round(path.getLength() / 60));
    // No shadow: seen from above, a room's worth of cabling casts a second copy of itself across
    // the floor, and the copy is the louder of the two.
    const mesh = new THREE.Mesh(new THREE.TubeGeometry(path, segments, radius, 10, false), material);
    scene.add(mesh);
    const pick = new THREE.Mesh(
      new THREE.TubeGeometry(path, Math.ceil(segments / 3), Math.max(radius, MIN_PICK_RADIUS), 6, false),
      pickMaterial
    );
    pick.layers.set(PICK_LAYER);
    scene.add(pick);
    return { mesh, material, pick };
  }

  const runViews = runs.map(function (run) {
    const [a, c, b] = run.points.map((p) => new THREE.Vector3(...p));
    const { mesh, material, pick } = tube(new THREE.QuadraticBezierCurve3(a, c, b), run.radius, run.colour);
    /** @type {CablingView} */
    const view = { run, material, meshes: [mesh], pickables: [pick], rackIds: run.rackIds };
    pick.userData.run = view;
    return view;
  });

  const exitViews = exits.map(function (exit) {
    const { mesh, material, pick } = tube(stage.roundedPath(exit.points, CORNER_RADIUS), exit.radius, exit.colour);
    const last = exit.points[exit.points.length - 1];
    const marker = new THREE.Mesh(new THREE.SphereGeometry(exit.marker, 24, 16), material);
    marker.position.set(...last);
    marker.layers.enable(PICK_LAYER);
    scene.add(marker);
    const name = stage.label(exit.label, 'lens-3d__end');
    name.position.set(last[0], last[1] + exit.marker + 40, last[2]);
    name.center.set(0.5, 1);
    scene.add(name);
    /** @type {CablingView} */
    const view = { exit, material, name, meshes: [mesh, marker], pickables: [pick, marker], rackIds: [exit.rackId] };
    pick.userData.exit = view;
    marker.userData.exit = view;
    return view;
  });

  /* ----------------------------------------------------------------------
   * Filters and the pointer
   * ------------------------------------------------------------------- */

  /** @param {string} group */
  function legendBands(group) {
    return new Set(legend.bands(group));
  }

  /**
   * @param {string} group
   * @param {string[]} ids
   */
  function finderKeeps(group, ids) {
    const picked = finder.picked(group);
    return !picked.size || ids.some((id) => picked.has(id));
  }

  /* Whether a rack survives every narrowing: the colouring's legend, each finder that carries
     ids for it, and the find box. The same three the plan applies with classes. */
  /**
   * @param {RackView} view
   * @param {Set<string>} bands
   */
  function rackInFocus({ rack, item }, bands) {
    if (bands.size && !bands.has(rack.band)) return false;
    const kept = Object.entries(rack.filters).every(([group, ids]) =>
      finderKeeps(group, String(ids).split(/\s+/).filter(Boolean))
    );
    return kept && plan.matchesSearch(RACK.findBy(item));
  }

  function apply() {
    const bands = legendBands('racks');
    const hovered = stage.hovered();
    const showNames = stage.showNames();
    /** @type {Set<number>} */
    const inFocus = new Set();

    // Hovering a device lights the rack it is in, as hovering the rack does.
    const hoveredRack = hovered?.box ? hovered.rack : hovered;
    rackViews.forEach(function (view) {
      const kept = rackInFocus(view, bands);
      if (kept) inFocus.add(view.rack.id);
      const opacity = kept ? 1 : FILTERED_OPACITY;
      [...view.materials, ...view.detailMaterials, ...(view.devices?.materials ?? [])].forEach((material) =>
        stage.setOpacity(material, opacity)
      );
      view.mesh.castShadow = kept;
      const lit = hoveredRack === view;
      view.outline.visible = lit;
      view.name.visible = kept && (showNames || lit);
      view.name.userData.priority = lit;
    });

    // An area lights up under the pointer and recedes when the find box names something else, as on the plan.
    areaViews.forEach(function (view) {
      const found = plan.matchesSearch(AREA.findBy(view.item));
      const lit = found && hovered === view;
      view.material.opacity = lit ? AREA_LIT_OPACITY : view.resting * (found ? 1 : FILTERED_OPACITY);
      view.outlineMaterial.opacity = lit ? 1 : found ? 0.8 : 0.8 * FILTERED_OPACITY;
    });

    // Cabling belongs to the racks it joins: hovering a rack lights it, and a rack left out by a
    // filter takes its cabling with it. Hidden rather than faded, because cabling to the same
    // place off the floor ends on the same corner of the room, and six faded tubes drawn on one
    // path stack back up to a solid one.
    const hoveredRackId = hoveredRack?.rack ? hoveredRack.rack.id : null;
    [...runViews, ...exitViews].forEach(function (view) {
      const kept = view.rackIds.every((id) => inFocus.has(id));
      view.meshes.concat(view.pickables).forEach((mesh) => (mesh.visible = kept));
      const lit = hovered === view || view.rackIds.includes(hoveredRackId);
      view.material.emissiveIntensity = lit ? 0.45 : 0;
      // A run between two racks rests faint and is drawn in full for the rack under the pointer.
      if (view.run) stage.setOpacity(view.material, lit ? 1 : RESTING_RUN_OPACITY);
      if (view.name) view.name.visible = kept && lit;
    });

    stage.requestRender();
  }

  document.addEventListener(EVENTS.FILTER, apply);
  document.addEventListener(EVENTS.FINDER, apply);
  plan.onSearch(apply);
  stage.onNames(apply);

  const pickable = [
    ...rackViews.map((v) => v.mesh),
    ...[...runViews, ...exitViews].flatMap((v) => v.pickables),
    ...areaViews.map((v) => v.mesh),
  ];

  stage.setPicking({
    objects: () =>
      display === DISPLAY.DEVICES
        ? pickable.concat(rackViews.flatMap((view) => (view.devices ? [view.devices.mesh] : [])))
        : pickable,
    choose(hits) {
      const first = hits[0];
      if (!first) return null;
      const data = first.object.userData;
      if (data.targetAt) return data.targetAt(first.faceIndex);
      return data.rack || data.exit || data.run || data.area || null;
    },
    describe(target) {
      if (target.box) return cardLines(DEVICE.card(DEVICE.fromScene(target.box.device, target.rack.rack.name)));
      if (target.run) return cardLines(CABLE.card(CABLE.fromRun(target.run)));
      if (target.exit) return cardLines(CABLE.card(CABLE.fromExit(target.exit)));
      if (target.area) return cardLines(AREA.card(target.item));
      return cardLines(RACK.card(target.item));
    },
    hover: apply,
    // A rack leads inside it, as it does on the plan; an exit leads to what it reaches.
    click(target, event) {
      if (target?.box) follow(target.rack.rack.url, event);
      else if (target?.rack) follow(target.rack.url, event);
      else if (target?.exit) follow(target.exit.url, event);
      else if (target?.area) follow(target.area.url, event);
    },
  });

  stage.onThemeChange(paintRoom);

  /* ----------------------------------------------------------------------
   * The first frame
   * ------------------------------------------------------------------- */

  let lowX = 0;
  let lowZ = 0;
  let highX = room.width;
  let highZ = room.depth;
  let top = racks.reduce((high, rack) => Math.max(high, rack.height), 0);
  [...runs, ...exits].forEach(function (cabling) {
    cabling.points.forEach(function ([x, y, z]) {
      lowX = Math.min(lowX, x);
      highX = Math.max(highX, x);
      lowZ = Math.min(lowZ, z);
      highZ = Math.max(highZ, z);
      top = Math.max(top, y);
    });
  });
  stage.setBounds([lowX, 0, lowZ], [highX, top + 200, highZ], { sun: [0.25, 1.8, 0.35] });
  // Not below the floor: the room is a slab, and from under it nothing is where it should be.
  stage.controls.maxPolarAngle = Math.PI * 0.49;

  paintRoom();
  stage.start(VIEWS, 'angle', { names: true });
  if (display === DISPLAY.DEVICES) setDisplay(DISPLAY.DEVICES);
  else markRacks();
}

/**
 * Draws the floor in 3D in `[data-lens-3d]`, or hands the floor to the plan when it cannot.
 * @param {import('contracts/floor3d_config').Floor3DConfig} config
 * @param {Omit<Floor3dParts, 'element'>} parts
 */
export function startFloor3d(config, parts) {
  const element = document.querySelector('[data-lens-3d]');
  if (!element) return;
  const { state, exporter, plan } = parts;
  openStage(element, config, 'floor', (stage) => build(stage, config, { ...parts, element }), { state, exporter }).then(
    function (drawn) {
      if (drawn) return;
      plan.unavailable(requiredElement(element, '[data-lens-3d-message]').textContent);
    }
  );
}
