/* Written by make js-contracts from netbox_spatial_lens/contracts/: change the schema, then run it. */

/**
 * What the layout editor page gives the area editor (#lens-areas-config), built in areas.editor_config.
 */
export interface AreasConfig {
  floorId: number;
  placementsUrl: string;
  canAdd: boolean;
  canDelete: boolean;
  maxCorners: number;
  side: number;
}
