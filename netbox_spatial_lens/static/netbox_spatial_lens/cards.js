// A hover card is data, which the plan and the map show as markup and the 3D stages as lines.
import { escapeHtml } from 'lens/core';

/**
 * What a hover card says, whichever drawing shows it.
 * @typedef {object} Card
 * @property {string} title
 * @property {string} [status]
 * @property {string} [subtitle] The line under the title, such as the two ends of a circuit.
 * @property {{ value: string, colour: string } | null} [reading] The colouring's reading.
 * @property {[string, string][]} [facts]
 * @property {string[]} [notes] Lines after the facts.
 * @property {string | null} [action] What a click does.
 * @property {string | null} [actionUrl] Where the action leads, for a card that holds a link.
 */

/**
 * A card as the plan and the map show it.
 * @param {Card} card
 * @returns {string}
 */
export function cardHtml(card) {
  const status = card.status ? `<span class="lens-card__status">${escapeHtml(card.status)}</span>` : '';
  const subtitle = card.subtitle ? `<div class="lens-card__links">${escapeHtml(card.subtitle)}</div>` : '';
  const reading = card.reading
    ? `<div class="lens-card__reading"><span class="lens-swatch" style="background: ${escapeHtml(
        card.reading.colour
      )};"></span>${escapeHtml(card.reading.value)}</div>`
    : '';
  const rows = (card.facts || [])
    .map(([label, value]) => `<tr><th>${escapeHtml(label)}</th><td>${escapeHtml(value)}</td></tr>`)
    .join('');
  const notes = (card.notes || []).map((note) => `<div class="lens-card__links">${escapeHtml(note)}</div>`).join('');
  let action = '';
  if (card.action && card.actionUrl) {
    action = `<a class="lens-card__action" href="${escapeHtml(card.actionUrl)}">${escapeHtml(card.action)}</a>`;
  } else if (card.action) {
    action = `<div class="lens-card__action">${escapeHtml(card.action)}</div>`;
  }
  return (
    `<div class="lens-card__head"><strong>${escapeHtml(card.title)}</strong>${status}</div>` +
    subtitle +
    reading +
    (rows ? `<table class="lens-card__facts">${rows}</table>` : '') +
    notes +
    action
  );
}

/**
 * A card as a 3D stage shows it: a title, plain lines, and the action.
 * @param {Card} card
 * @returns {{ title: string, lines: string[], action: string | null }}
 */
export function cardLines(card) {
  return {
    title: card.title,
    lines: [
      card.subtitle,
      card.reading?.value,
      ...(card.facts || []).map(([label, value]) => `${label}: ${value}`),
      ...(card.notes || []),
    ].flatMap((line) => (line ? [line] : [])),
    action: card.action || null,
  };
}
