// Many meshes joined into one index grouped by material: each triangle still names the object it came from.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { groupByMaterial } from '../../static/netbox_spatial_lens/batch.js';

const CHASSIS = { name: 'chassis' };
const IMAGE = { name: 'image' };
const ATLAS = { name: 'atlas' };

// Three objects of two triangles a material, each on its own vertices (owner × 10 and up).
function pieces() {
  return [
    [0, [CHASSIS, IMAGE]],
    [1, [CHASSIS, ATLAS]],
    [2, [CHASSIS, IMAGE]],
  ].flatMap(([owner, materials]) =>
    materials.map((material, at) => ({
      owner,
      material,
      indices: [0, 1, 2, 1, 2, 3].map((vertex) => owner * 10 + at * 4 + vertex),
    }))
  );
}

test('the materials keep the order they first came in, and each group holds all of one material', () => {
  const { materials, groups, indices } = groupByMaterial(pieces());
  assert.deepEqual(materials, [CHASSIS, IMAGE, ATLAS]);
  assert.deepEqual(groups, [
    { start: 0, count: 18, materialIndex: 0 },
    { start: 18, count: 12, materialIndex: 1 },
    { start: 30, count: 6, materialIndex: 2 },
  ]);
  assert.equal(indices.length, 36);
});

test('every triangle names the object whose vertices it is drawn from', () => {
  const { indices, owners } = groupByMaterial(pieces());
  assert.equal(owners.length, indices.length / 3);
  owners.forEach(function (owner, triangle) {
    const vertices = indices.slice(triangle * 3, triangle * 3 + 3);
    assert.ok(
      vertices.every((vertex) => Math.floor(vertex / 10) === owner),
      `triangle ${triangle} (${vertices}) named ${owner}`
    );
  });
});

test('nothing to join is an empty mesh', () => {
  assert.deepEqual(groupByMaterial([]), { materials: [], indices: [], groups: [], owners: [] });
});
