/* Written by make js-contracts from netbox_spatial_lens/contracts/: change the schema, then run it. */

/**
 * One line of a hover card: a label and its value.
 *
 * @minItems 2
 * @maxItems 2
 */
export type Fact = [string, string];
/**
 * A point in millimetres: x, y, z.
 *
 * @minItems 3
 * @maxItems 3
 */
export type Point = [number, number, number];

/**
 * What the floor page gives the 3D floor (#lens-floor3d-config), built in views.FloorView and floor_scene.
 */
export interface Floor3DConfig {
  enabled: boolean;
  threeBase: string;
  scene: {
    room: {
      width: number;
      depth: number;
      step: number;
    };
    racks: FloorRack[];
    runs: FloorRun[];
    exits: FloorExit[];
    layers: FloorLayer[];
    areas: FloorArea[];
  };
  devicesUrl: string;
  colours: {
    highlight: string;
    highlightDark: string;
  };
}
export interface FloorRack {
  id: number;
  name: string;
  assetTag: string;
  url: string;
  x: number;
  z: number;
  rotation: number;
  width: number;
  depth: number;
  height: number;
  colour: string;
  band: string;
  hasData: boolean;
  value: string;
  fraction: number | null;
  gauge: string;
  estimated: boolean;
  facts: Fact[];
  filters: Filters;
}
/**
 * What each finder of the page matches this item on, by finder group.
 */
export interface Filters {
  [k: string]: string;
}
export interface FloorRun {
  label: string;
  colour: string;
  /**
   * @minItems 2
   * @maxItems 2
   */
  rackIds: [number, number];
  points: Point[];
  radius: number;
}
export interface FloorExit {
  label: string;
  title: string;
  url: string;
  kind: string;
  colour: string;
  rackId: number;
  points: Point[];
  radius: number;
  marker: number;
}
export interface FloorLayer {
  source: string;
  x: number;
  y: number;
  width: number;
  height: number;
  rotation: number;
  opacity: number;
}
/**
 * A location laid flat on the floor, in millimetres on the floor's x and z.
 */
export interface FloorArea {
  name: string;
  /**
   * @minItems 3
   */
  points: [[number, number], [number, number], [number, number], ...[number, number][]];
  colour: string;
  fill: string;
  outline: string;
  faint: boolean;
  dashed: boolean;
  value: string;
  band: string;
  facts: Fact[];
  url: string;
}
