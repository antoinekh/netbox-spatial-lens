/*
 * The IP space page's drawing: the hover card over the heat map, the labels that keep one size on
 * screen, and the find box. The server placed and coloured every block, so the script only reads
 * what it drew.
 */
import { cardHtml } from 'lens/cards';
import { requiredElement } from 'lens/core';
import { PREFIX } from 'lens/kinds';

const SEARCHED_OUT = 'is-searched-out';

/** The IP space page: its hover card, its labels and its find box. */
export function startIpSpace() {
  const frame = requiredElement(document, '[data-lens-ip]');
  const hover = requiredElement(frame, '[data-lens-hover]');
  /** @type {SVGSVGElement} */
  const map = requiredElement(frame, 'svg');

  // Beside the pointer, and turned back inside the frame near an edge.
  /** @param {PointerEvent} event */
  function place(event) {
    const box = frame.getBoundingClientRect();
    const card = hover.getBoundingClientRect();
    let left = event.clientX - box.left + 16;
    if (left + card.width > box.width) left = event.clientX - box.left - card.width - 16;
    let top = event.clientY - box.top + 16;
    if (top + card.height > box.height) top = event.clientY - box.top - card.height - 16;
    hover.style.left = `${Math.max(0, left)}px`;
    hover.style.top = `${Math.max(0, top)}px`;
  }

  // The only writer of the hovered block: one block, or none.
  /** @type {Element | null} */
  let current = null;
  /** @param {Element | null} block */
  function setHovered(block) {
    if (block === current) return;
    if (current) current.classList.remove('is-hovered');
    current = block;
    if (block) {
      block.classList.add('is-hovered');
      hover.innerHTML = cardHtml(PREFIX.card(PREFIX.read(block)));
    }
    hover.hidden = !block;
  }

  frame.addEventListener('pointermove', function (event) {
    setHovered(/** @type {Element} */ (event.target).closest(PREFIX.selector));
    if (current) place(event);
  });
  frame.addEventListener('pointerleave', () => setHovered(null));

  /* Labels keep one size on screen, so the map tells them its scale and drops each label that
     no longer fits its block once drawn. */
  function fitLabels() {
    const width = map.getBoundingClientRect().width;
    if (!width) return;
    const scale = map.viewBox.baseVal.width / width;
    map.style.setProperty('--lens-ip-scale', String(scale));
    map.querySelectorAll('.lens-ip-block.is-top').forEach(function (block) {
      /** @type {SVGTextElement[]} */
      const labels = Array.from(block.querySelectorAll('text.lens-ip-label'));
      if (!labels.length) return;
      block.classList.remove('is-unlabelled');
      /** @type {SVGRectElement} */
      const room = requiredElement(block, 'rect');
      const bounds = room.getBBox();
      const widest = Math.max(...labels.map((label) => label.getBBox().width));
      const fits = widest + 16 * scale <= bounds.width && 44 * scale <= bounds.height;
      block.classList.toggle('is-unlabelled', !fits);
    });
  }
  fitLabels();
  new ResizeObserver(fitLabels).observe(map);

  // A prefix whose address or description does not hold what is typed recedes, as a rack does on the floor.
  const find = /** @type {HTMLInputElement | null} */ (document.querySelector('[data-lens-find]'));
  if (find) {
    const blocks = Array.from(frame.querySelectorAll('[data-find]'));
    find.addEventListener('input', function () {
      const needle = find.value.trim().toLowerCase();
      blocks.forEach((block) =>
        block.classList.toggle(SEARCHED_OUT, Boolean(needle) && !(block.dataset.find || '').includes(needle))
      );
    });
  }
}
