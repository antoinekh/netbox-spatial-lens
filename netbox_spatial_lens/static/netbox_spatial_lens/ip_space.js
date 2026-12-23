/*
 * The IP space page's drawing: the hover card over the heat map, the labels that keep one size on
 * screen, and the find box. The server placed and coloured every block, so the script only reads
 * what it drew.
 */
import { cardHtml } from 'lens/cards';
import { requiredData, requiredElement, requiredNumber } from 'lens/core';
import { PREFIX } from 'lens/kinds';

// The class on what the find box leaves out; this page is its only writer.
const SEARCHED_OUT = 'is-searched-out';
const UNLABELLED = 'is-unlabelled';
// The room a label needs around its text, in screen pixels: its inset and its two lines.
const LABEL_INSET = 16;
const LABEL_HEIGHT = 44;

/**
 * The IP space page: its hover card, its labels and its find box.
 * @param {import('lens/page').SharedParts} parts
 */
export function startIpSpace({ state }) {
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

  /* Labels keep one size on screen, so each labelled block learns the map's scale and drops a label
     that no longer fits. The sizes and label lengths are read once from what the server wrote, and
     only the labelled blocks take the scale, so a resize restyles them and not the thousands below. */
  const labelled = Array.from(map.querySelectorAll('[data-chars]'), function (block) {
    const room = /** @type {SVGRectElement} */ (requiredElement(block, 'rect'));
    return {
      block: /** @type {SVGGElement} */ (block),
      width: room.width.baseVal.value,
      height: room.height.baseVal.value,
      chars: requiredNumber(/** @type {HTMLElement} */ (block), 'chars'),
    };
  });
  // The labels are monospaced, so one measure gives the width of every character in screen pixels.
  let charWidth = 0;
  function measure() {
    const { block } = labelled[0];
    // Shown and at the size it has unscaled, or the measure would be of nothing or of the last fit.
    block.classList.remove(UNLABELLED);
    block.style.removeProperty('--lens-ip-scale');
    const sample = /** @type {SVGTextElement} */ (requiredElement(block, 'text'));
    charWidth = sample.getComputedTextLength() / (sample.textContent || ' ').length;
  }
  function fitLabels() {
    const width = map.getBoundingClientRect().width;
    if (!width || !labelled.length) return;
    if (!charWidth) measure();
    const scale = map.viewBox.baseVal.width / width;
    for (const { block, width: room, height, chars } of labelled) {
      block.style.setProperty('--lens-ip-scale', String(scale));
      block.classList.toggle(
        UNLABELLED,
        (chars * charWidth + LABEL_INSET) * scale > room || LABEL_HEIGHT * scale > height
      );
    }
  }
  fitLabels();
  new ResizeObserver(fitLabels).observe(map);
  // On a first visit the labels' font is still loading, and the narrower one standing in for it would
  // keep labels that spill out of their blocks.
  document.fonts.ready.then(function () {
    charWidth = 0;
    fitLabels();
  });

  // A prefix whose address or description does not hold what is typed recedes, as a rack does on the floor.
  const find = /** @type {HTMLInputElement | null} */ (document.querySelector('[data-lens-find]'));
  if (find) {
    // The box, not the input inside it: the stylesheet draws the warning on the bordered label.
    const findBox = find.closest('.lens-find');
    const blocks = /** @type {HTMLElement[]} */ (Array.from(frame.querySelectorAll('[data-find]')));
    // The link into each container, by its block.
    /** @type {Map<Element, Element>} */
    const waysIn = new Map();
    frame.querySelectorAll('a[data-lens-keep-state]').forEach(function (link) {
      waysIn.set(requiredElement(link, '[data-find]'), link);
    });
    let term = '';

    // The only writer of the term, from the box, the link or Escape.
    /** @param {string} typed */
    function setTerm(typed) {
      const next = typed.trim().toLowerCase();
      if (next === term) return;
      term = next;
      let shown = 0;
      // A search that found a container has done its work, and would grey out all it holds.
      /** @type {Element[]} */
      const done = [];
      for (const block of blocks) {
        const out = Boolean(term) && !requiredData(block, 'find').includes(term);
        block.classList.toggle(SEARCHED_OUT, out);
        if (out) continue;
        shown += 1;
        const wayIn = waysIn.get(block);
        if (term && wayIn) done.push(wayIn);
      }
      if (findBox) findBox.classList.toggle('is-empty', Boolean(term) && shown === 0);
      state.set('find', term ? [term] : [], done);
    }

    find.addEventListener('input', () => setTerm(find.value));
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape' || !term) return;
      find.value = '';
      setTerm('');
    });
    // A term carried in the link, from a reload, a shared link or the map around this one.
    find.value = state.get('find')[0] || '';
    setTerm(find.value);
  }
}
