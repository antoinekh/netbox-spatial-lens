/*
 * Many meshes drawn as one.
 *
 * A draw call costs the same for twelve triangles as for twelve thousand, so a room of small
 * objects is drawn fastest as one index with a group per material. Picking still needs the object
 * a hit triangle came from, which this keeps beside the index.
 */

/**
 * Joins pieces of index into one, grouped by material in the order the materials first come.
 * @param {{ owner: number, material: any, indices: number[] }[]} pieces
 * @returns {{
 *   materials: any[],
 *   indices: number[],
 *   groups: { start: number, count: number, materialIndex: number }[],
 *   owners: number[],
 * }} `owners[t]` is the owner of the piece triangle `t` of `indices` came from.
 */
export function groupByMaterial(pieces) {
  /** @type {Map<any, typeof pieces>} */
  const byMaterial = new Map();
  pieces.forEach(function (piece) {
    if (!byMaterial.has(piece.material)) byMaterial.set(piece.material, []);
    byMaterial.get(piece.material).push(piece);
  });
  const materials = [...byMaterial.keys()];
  /** @type {number[]} */
  const indices = [];
  /** @type {{ start: number, count: number, materialIndex: number }[]} */
  const groups = [];
  /** @type {number[]} */
  const owners = [];
  materials.forEach(function (material, materialIndex) {
    const start = indices.length;
    byMaterial.get(material).forEach(function (piece) {
      indices.push(...piece.indices);
      for (let at = 0; at < piece.indices.length; at += 3) owners.push(piece.owner);
    });
    groups.push({ start, count: indices.length - start, materialIndex });
  });
  return { materials, indices, groups, owners };
}
