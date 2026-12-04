/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * One line of a hover card: a label and its value.
 *
 * @minItems 2
 * @maxItems 2
 */
export type Fact = [string, string];

/**
 * What the world page gives the map (#lens-map-config), built in views.WorldView from world.WorldMap.
 */
export interface MapConfig {
  tileUrl: string;
  attribution: string;
  mapCss: string;
  mapJs: string;
  glyphs: string;
  colours: {
    highlight: string;
    label: string;
    halo: string;
    dark: {
      highlight: string;
      label: string;
      halo: string;
    };
  };
  nodes: MapNode[];
  links: MapLink[];
}
/**
 * A site or a provider with coordinates; one without any is left out.
 */
export interface MapNode {
  key: string;
  label: string;
  kind: "site" | "provider";
  lat: number;
  lon: number;
  radius: number;
  colour: string;
  band: string;
  detail: string;
  url: string;
  action: string;
  status: string;
  facts: Fact[];
  links: number;
}
/**
 * A circuit between two nodes that both have coordinates.
 */
export interface MapLink {
  id: number;
  a: string;
  z: string;
  width: number;
  label: string;
  colour: string;
  band: string;
  url: string;
  cid: string;
  status: string;
  facts: Fact[];
}
