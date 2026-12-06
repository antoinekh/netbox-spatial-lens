/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * A box in millimetres: centre x, y, z, then width, height and depth.
 *
 * @minItems 6
 * @maxItems 6
 */
export type Box = [number, number, number, number, number, number];
/**
 * A point in millimetres: x, y, z.
 *
 * @minItems 3
 * @maxItems 3
 */
export type Point = [number, number, number];

/**
 * What the rack page gives the 3D rack (#lens-rack3d-config), built in views.RackLensView and scene.
 */
export interface Rack3DConfig {
  enabled: boolean;
  threeBase: string;
  scene: {
    rack: SceneRack;
    devices: SceneDevice[];
    cables: SceneCable[];
    reservations: SceneBand[];
    free: SceneBand[];
  };
  colours: {
    highlight: string;
    highlightDark: string;
    reserved: string;
  };
}
/**
 * The cabinet frame of cabinetFrame in common.json, with the rack's own name, units and managers.
 */
export interface SceneRack {
  width: number;
  depth: number;
  height: number;
  plinth: number;
  interior: number;
  faceplate: number;
  frontRailZ: number;
  rearRailZ: number;
  name: string;
  unitHeight: number;
  /**
   * The cable managers by side: their x and width.
   */
  managers: {
    /**
     * @minItems 2
     * @maxItems 2
     */
    [k: string]: [number, number];
  };
  /**
   * Each unit number and the height of its bottom edge.
   */
  units: [number, number][];
}
/**
 * One device in its cabinet, as the rack view and the floor's Devices view draw it.
 */
export interface SceneDevice {
  id: number;
  label: string;
  url: string;
  assetTag: string;
  box: Box;
  facing: "front" | "rear";
  images: {
    front: string;
    rear: string;
  };
  colour: string;
  band: string;
  facts: string[];
  filters: Filters;
}
/**
 * What each finder of the page matches this item on, by finder group.
 */
export interface Filters {
  [k: string]: string;
}
export interface SceneCable {
  id: number;
  kind: string;
  colour: string;
  deviceId: number;
  peerDeviceId: number | null;
  termination: string;
  internal: boolean;
  label: string;
  endLabel: string | null;
  points: Point[];
}
/**
 * Reserved or free units: the reservation's id, or null for a free band.
 */
export interface SceneBand {
  id: number | null;
  label: string;
  box: Box;
}
