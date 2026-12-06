// Many meshes drawn as one index with a group per material, because a draw call costs the same for
// twelve triangles as for twelve thousand.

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
    const same = byMaterial.get(piece.material);
    if (same) same.push(piece);
    else byMaterial.set(piece.material, [piece]);
  });
  const materials = [...byMaterial.keys()];
  /** @type {number[]} */
  const indices = [];
  /** @type {{ start: number, count: number, materialIndex: number }[]} */
  const groups = [];
  /** @type {number[]} */
  const owners = [];
  [...byMaterial.values()].forEach(function (same, materialIndex) {
    const start = indices.length;
    same.forEach(function (piece) {
      indices.push(...piece.indices);
      for (let at = 0; at < piece.indices.length; at += 3) owners.push(piece.owner);
    });
    groups.push({ start, count: indices.length - start, materialIndex });
  });
  return { materials, indices, groups, owners };
}
