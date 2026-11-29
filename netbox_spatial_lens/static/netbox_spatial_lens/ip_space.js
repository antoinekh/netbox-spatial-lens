/*
 * IP space: the hover card over the heat map. The server placed and coloured every block, so the
 * script only says what the pointer is on.
 */
(function () {
  'use strict';

  const frame = document.querySelector('[data-lens-ip]');
  if (!frame) return;
  const hover = frame.querySelector('[data-lens-hover]');

  function esc(value) {
    const node = document.createElement('span');
    node.textContent = value == null ? '' : String(value);
    return node.innerHTML;
  }

  function cardFor(block) {
    let facts = [];
    try {
      facts = JSON.parse(block.dataset.facts || '[]');
    } catch (error) {
      facts = [];
    }
    const rows = facts.map(([label, value]) => `<tr><th>${esc(label)}</th><td>${esc(value)}</td></tr>`).join('');
    const reading = block.dataset.value
      ? `<div class="lens-card__reading"><span class="lens-swatch" style="background: ${esc(
          block.dataset.colour
        )};"></span>${esc(block.dataset.value)}</div>`
      : '';
    const action = block.dataset.action ? `<div class="lens-card__action">${esc(block.dataset.action)}</div>` : '';
    return (
      `<div class="lens-card__head"><strong>${esc(block.dataset.name)}</strong></div>` +
      reading +
      (rows ? `<table class="lens-card__facts">${rows}</table>` : '') +
      action
    );
  }

  // Beside the pointer, and turned back inside the frame near an edge.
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
  let current = null;
  function setHovered(block) {
    if (block === current) return;
    if (current) current.classList.remove('is-hovered');
    current = block;
    if (block) {
      block.classList.add('is-hovered');
      hover.innerHTML = cardFor(block);
    }
    hover.hidden = !block;
  }

  frame.addEventListener('pointermove', function (event) {
    setHovered(event.target.closest('[data-lens-ip-block]'));
    if (current) place(event);
  });
  frame.addEventListener('pointerleave', () => setHovered(null));

  /* Labels keep one size on screen, so the map tells them its scale and drops each label that
     no longer fits its block once drawn. */
  const map = frame.querySelector('svg');
  function fitLabels() {
    const width = map.getBoundingClientRect().width;
    if (!width) return;
    const scale = map.viewBox.baseVal.width / width;
    map.style.setProperty('--lens-ip-scale', scale);
    map.querySelectorAll('.lens-ip-block.is-top').forEach(function (block) {
      const labels = block.querySelectorAll('.lens-ip-label');
      if (!labels.length) return;
      block.classList.remove('is-unlabelled');
      const room = block.querySelector('rect').getBBox();
      const widest = Math.max(...[...labels].map((label) => label.getBBox().width));
      const fits = widest + 16 * scale <= room.width && 44 * scale <= room.height;
      block.classList.toggle('is-unlabelled', !fits);
    });
  }
  fitLabels();
  new ResizeObserver(fitLabels).observe(map);

  // A prefix whose address or description does not hold what is typed recedes, as a rack does on the floor.
  const find = document.querySelector('[data-lens-find]');
  if (find) {
    const blocks = frame.querySelectorAll('[data-find]');
    find.addEventListener('input', function () {
      const needle = find.value.trim().toLowerCase();
      blocks.forEach((block) => block.classList.toggle('is-searched-out', Boolean(needle) && !block.dataset.find.includes(needle)));
    });
  }
})();
