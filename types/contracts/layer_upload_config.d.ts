/* Written by make js-contracts from netbox_spatial_lens/tests/contracts/: change the schema, then run it. */

/**
 * What the background layer form gives its PDF converter (#lens-layer-upload-config), built in views.FloorLayerEditView.
 */
export interface LayerUploadConfig {
  /**
   * Where pdf.js loads from; empty turns PDF conversion off.
   */
  pdfjsBase: string;
}
