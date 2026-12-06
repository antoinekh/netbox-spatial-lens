/*
 * Many small pictures drawn into a few textures, an atlas.
 *
 * A room of devices has hundreds of name faces. A texture each is hundreds of megabytes for the
 * GPU, and the first frame waits seconds for them; side by side in a page they are one upload,
 * and a face is a rectangle of that page.
 */

/**
 * A place in an atlas, in pixels from the top left of its page.
 * @typedef {{ page: number, x: number, y: number, width: number, height: number }} Place
 */

/**
 * Places each size on shelves, tallest first, and starts a new page when one is full. Each page is
 * as tall as what it holds. `padding` is kept clear around every place, so a texture filtered at a
 * distance does not bleed one face into the next.
 * @param {{ width: number, height: number }[]} sizes
 * @param {{ pageWidth: number, pageHeight: number, padding: number }} options
 * @returns {{ pages: { width: number, height: number }[], places: Place[] }} The places in the order of `sizes`.
 */
export function pack(sizes, { pageWidth, pageHeight, padding }) {
  /** @type {{ width: number, height: number }[]} */
  const pages = [];
  /** @type {Place[]} */
  const places = new Array(sizes.length);
  const order = sizes.map((_, index) => index).sort((a, b) => sizes[b].height - sizes[a].height);
  let x = 0;
  let y = 0;
  let shelf = 0;

  order.forEach(function (index) {
    const { width, height } = sizes[index];
    if (width + 2 * padding > pageWidth || height + 2 * padding > pageHeight) {
      throw new Error(`a face of ${width} × ${height} does not fit a page of ${pageWidth} × ${pageHeight}`);
    }
    if (!pages.length || x + width + 2 * padding > pageWidth) {
      y += shelf;
      x = 0;
      shelf = height + 2 * padding;
      if (!pages.length || y + shelf > pageHeight) {
        pages.push({ width: pageWidth, height: 0 });
        y = 0;
      }
    }
    places[index] = { page: pages.length - 1, x: x + padding, y: y + padding, width, height };
    pages[pages.length - 1].height = y + shelf;
    x += width + 2 * padding;
  });
  return { pages, places };
}

/**
 * The texture coordinates of a place, `[u0, v0, u1, v1]`: a texture made from a canvas is flipped,
 * so v runs up from the bottom of the page.
 * @param {Place} place
 * @param {{ width: number, height: number }} page
 * @returns {[number, number, number, number]}
 */
export function uvOf(place, page) {
  return [
    place.x / page.width,
    1 - (place.y + place.height) / page.height,
    (place.x + place.width) / page.width,
    1 - place.y / page.height,
  ];
}

/**
 * Draws faces into pages of canvas and makes a texture of each page.
 * @param {{ width: number, height: number, paint: (context: CanvasRenderingContext2D, place: Place) => void }[]} faces
 * @param {{ pageWidth: number, pageHeight: number, padding: number, texture: (canvas: HTMLCanvasElement) => any }} options
 * @returns {{ face: (index: number) => { texture: any, uv: [number, number, number, number] } }}
 */
export function buildAtlas(faces, { texture, ...options }) {
  const { pages, places } = pack(faces, options);
  const contexts = pages.map(function (page) {
    const canvas = document.createElement('canvas');
    canvas.width = page.width;
    canvas.height = page.height;
    return /** @type {CanvasRenderingContext2D} */ (canvas.getContext('2d'));
  });
  faces.forEach((face, index) => face.paint(contexts[places[index].page], places[index]));
  const textures = contexts.map((context) => texture(context.canvas));
  return {
    face: (index) => ({
      texture: textures[places[index].page],
      uv: uvOf(places[index], pages[places[index].page]),
    }),
  };
}
