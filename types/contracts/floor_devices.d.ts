/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * A box in millimetres: centre x, y, z, then width, height and depth.
 *
 * @minItems 6
 * @maxItems 6
 */
export type Box = [number, number, number, number, number, number];

/**
 * The answer of the API floors/<id>/devices/, read by the floor's Devices view; built in floor_scene.build_floor_devices.
 */
export interface FloorDevices {
  racks: FloorDevicesRack[];
}
export interface FloorDevicesRack {
  id: number;
  cabinet: CabinetFrame;
  devices: SceneDevice[];
}
/**
 * A cabinet's outer and inner sizes, in millimetres.
 */
export interface CabinetFrame {
  width: number;
  depth: number;
  height: number;
  plinth: number;
  interior: number;
  faceplate: number;
  frontRailZ: number;
  rearRailZ: number;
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
