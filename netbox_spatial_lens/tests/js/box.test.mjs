// The sides of Three.js's BoxGeometry, as the 3D drawings take them: a release that lays them out otherwise would
// put the names on the wrong side and the roof on a wall, without an error.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { BoxGeometry } from 'three';

import { BOX_SIDE, boxIndices, boxSideOf } from '../../static/netbox_spatial_lens/stage3d.js';

const OUTWARD = {
  [BOX_SIDE.PLUS_X]: [1, 0, 0],
  [BOX_SIDE.MINUS_X]: [-1, 0, 0],
  [BOX_SIDE.PLUS_Y]: [0, 1, 0],
  [BOX_SIDE.MINUS_Y]: [0, -1, 0],
  [BOX_SIDE.PLUS_Z]: [0, 0, 1],
  [BOX_SIDE.MINUS_Z]: [0, 0, -1],
};

test('each side of a box holds the vertices that face its way', () => {
  const box = new BoxGeometry(2, 4, 6);
  const { normal } = box.attributes;
  for (const side of Object.values(BOX_SIDE)) {
    const vertices = boxIndices(Array.from(box.index.array), [side]);
    assert.equal(vertices.length, 6);
    for (const vertex of vertices) {
      assert.equal(boxSideOf(vertex), side);
      assert.deepEqual([normal.getX(vertex), normal.getY(vertex), normal.getZ(vertex)], OUTWARD[side]);
    }
  }
});

test('the sides asked for come in the order asked for', () => {
  const index = Array.from(new BoxGeometry(1, 1, 1).index.array);
  const roofLast = boxIndices(index, [
    BOX_SIDE.PLUS_X,
    BOX_SIDE.MINUS_X,
    BOX_SIDE.MINUS_Y,
    BOX_SIDE.PLUS_Z,
    BOX_SIDE.MINUS_Z,
    BOX_SIDE.PLUS_Y,
  ]);
  assert.deepEqual(roofLast.slice(30).map(boxSideOf), Array(6).fill(BOX_SIDE.PLUS_Y));
  assert.deepEqual(roofLast.slice(0, 30).map(boxSideOf).includes(BOX_SIDE.PLUS_Y), false);
});
