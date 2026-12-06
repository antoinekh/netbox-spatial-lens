/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * What the layout editor page gives the editor (#lens-editor-config), written in floor_layout.html.
 */
export interface EditorConfig {
  floorId: number;
  placementsUrl: string;
  gridSize: number;
  canAdd: boolean;
  canDelete: boolean;
}
