// Packing many small faces into a few texture pages: every face gets its own place, inside a page, and its texture coordinates.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { pack, uvOf } from '../../static/netbox_spatial_lens/atlas.js';

const PAGE = { pageWidth: 100, pageHeight: 40, padding: 1 };

function overlaps(a, b) {
  return (
    a.page === b.page && a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
  );
}

test('every face is placed whole inside a page, clear of its padding, and of every other face', () => {
  const sizes = [10, 20, 10, 15, 10, 20, 10, 10, 15, 10].map((height) => ({ width: 30, height }));
  const { pages, places } = pack(sizes, PAGE);
  assert.equal(places.length, sizes.length);
  places.forEach(function (place, index) {
    assert.deepEqual([place.width, place.height], [sizes[index].width, sizes[index].height]);
    const page = pages[place.page];
    assert.ok(place.x >= PAGE.padding && place.y >= PAGE.padding, JSON.stringify(place));
    assert.ok(place.x + place.width + PAGE.padding <= page.width, JSON.stringify(place));
    assert.ok(place.y + place.height + PAGE.padding <= page.height, JSON.stringify(place));
    places.forEach(function (other, at) {
      if (at === index) return;
      const padded = { ...other, x: other.x - PAGE.padding, y: other.y - PAGE.padding };
      padded.width += 2 * PAGE.padding;
      padded.height += 2 * PAGE.padding;
      assert.ok(!overlaps(place, padded), `${index} and ${at} overlap`);
    });
  });
});

test('a page is as tall as what it holds, and a new page starts when one is full', () => {
  const { pages, places } = pack(
    Array.from({ length: 4 }, () => ({ width: 20, height: 10 })),
    PAGE
  );
  assert.deepEqual(pages, [{ width: 100, height: 12 }]);
  assert.deepEqual(new Set(places.map((place) => place.y)), new Set([1]));

  const full = pack(
    Array.from({ length: 10 }, () => ({ width: 30, height: 18 })),
    PAGE
  );
  assert.equal(full.pages.length, 2);
  assert.deepEqual(full.pages[0], { width: 100, height: 40 });
  assert.equal(full.places.filter((place) => place.page === 1).length, 4);
});

test('no faces, no pages', () => {
  assert.deepEqual(pack([], PAGE), { pages: [], places: [] });
});

test('a face wider or taller than a page is refused rather than drawn off it', () => {
  assert.throws(() => pack([{ width: 99, height: 10 }], PAGE), /does not fit/);
  assert.throws(() => pack([{ width: 10, height: 39 }], PAGE), /does not fit/);
});

test('the texture coordinates of a place run upwards from the bottom of its page', () => {
  assert.deepEqual(
    uvOf({ page: 0, x: 25, y: 10, width: 50, height: 20 }, { width: 100, height: 40 }),
    [0.25, 0.25, 0.75, 0.75]
  );
  assert.deepEqual(uvOf({ page: 0, x: 0, y: 0, width: 100, height: 10 }, { width: 100, height: 40 }), [0, 0.75, 1, 1]);
});
