/*
 * The kinds of object the drawings show: what each is, how a page finds it, what the find box
 * matches it on, which others it joins, and what hovering it shows.
 *
 * The plan, the editor, the zoom and the 3D room ask a kind rather than naming a class, so a new
 * kind of object on a floor, such as an area or a power panel, is one more entry here and an
 * element carrying `data-lens-kind`. The cards are built here for every drawing, as data: the
 * plan and the map show them as markup (`cardHtml`), the 3D stages as lines (`cardLines`).
 */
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
 * A kind of object drawn on a canvas, which a page cannot query, so it is known by its card alone.
 * @typedef {object} Kind
 * @property {string} name
 * @property {(item: any) => Card} card
 */

/**
 * A kind of object drawn as page elements, each carrying `data-lens-kind`.
 * @typedef {Kind & {
 *   selector: string,
 *   read: (element: Element) => any,
 *   key: (item: any) => string | null,
 *   findBy: (item: any) => string[],
 *   ends: (item: any) => string[],
 *   draggable: boolean,
 *   hovered: boolean,
 * }} PlanKind
 * `read` turns an element into the item the other functions take. `key` names an item that
 * others join, `findBy` gives what the find box matches, and `ends` the keys of the items it
 * joins. `draggable` is whether the layout editor moves it, and `hovered` whether the plan shows
 * its card on hover.
 */

/** @param {string | undefined} json */
function readFacts(json) {
  try {
    const facts = JSON.parse(json || '[]');
    return Array.isArray(facts) ? facts : [];
  } catch {
    return [];
  }
}

/** @returns {string[]} */
const none = () => [];

// The key a rack is joined by, which a cable names for each of its ends.
/** @param {string} id */
const rackKey = (id) => `rack:${id}`;

/** @type {PlanKind} */
export const RACK = Object.freeze({
  name: 'rack',
  selector: '[data-lens-kind="rack"]',
  read: (element) => ({
    id: element.dataset.rackId,
    name: element.dataset.name,
    assetTag: element.dataset.assetTag,
    band: element.dataset.band,
    colour: element.dataset.colour,
    value: element.dataset.value,
    facts: readFacts(element.dataset.facts),
  }),
  key: (rack) => (rack.id == null ? null : rackKey(rack.id)),
  // A name or an asset tag: the label on the cabinet, or the sticker on its door.
  findBy: (rack) => [rack.name || '', rack.assetTag || ''],
  ends: none,
  draggable: true,
  hovered: true,
  card: (rack) => ({
    title: rack.name,
    reading: rack.value ? { value: rack.value, colour: rack.colour } : null,
    facts: rack.facts,
    notes: rack.estimated ? ['Footprint estimated'] : [],
    action: 'Click to look inside',
  }),
});

const SVG_NS = 'http://www.w3.org/2000/svg';

/**
 * A rack drawn as the plan template draws one, centred on its origin, for the layout editor to
 * place: the cabinet, its front edge and its name, sized like the other names on `svg`.
 *
 * Built as nodes rather than as markup, so the name goes in as text: a rack name is free text
 * somebody types, and interpolated into `innerHTML` a rack named after an <img> tag would run its
 * onerror for everyone who opens the layout editor.
 * @param {SVGSVGElement} svg
 * @param {{ id: string, name: string, width: number, depth: number }} rack
 * @returns {SVGGElement}
 */
export function drawRack(svg, { id, name, width, depth }) {
  /** @param {string} tag @param {Record<string, string | number>} attributes */
  const shape = (tag, attributes) => {
    const node = /** @type {SVGElement} */ (document.createElementNS(SVG_NS, tag));
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
    return node;
  };
  const group = /** @type {SVGGElement} */ (shape('g', { class: 'lens-rack', 'data-lens-kind': RACK.name }));
  Object.assign(group.dataset, { rackId: id, name, width: String(width), depth: String(depth) });
  group.appendChild(
    shape('rect', { class: 'lens-rack-body', x: -width / 2, y: -depth / 2, width, height: depth, rx: 4 })
  );
  group.appendChild(shape('rect', { class: 'lens-rack-front', x: -width / 2, y: -depth / 2, width, height: 7 }));
  const label = shape('text', {
    class: 'lens-rack-label',
    x: 0,
    y: 0,
    'dominant-baseline': 'middle',
    'text-anchor': 'middle',
  });
  const sibling = /** @type {SVGElement | null} */ (svg.querySelector('.lens-rack-label'));
  if (sibling?.style.fontSize) label.style.fontSize = sibling.style.fontSize;
  label.textContent = name;
  group.appendChild(label);
  return group;
}

/** @type {PlanKind} */
export const CABLE = Object.freeze({
  name: 'cable',
  selector: '[data-lens-kind="cable"]',
  // A run names its two racks, an exit the one rack it leaves.
  read: (element) => ({
    ends: [element.dataset.rackA, element.dataset.rackB, element.dataset.rackId].filter(Boolean),
  }),
  key: () => /** @type {string | null} */ (null),
  findBy: none,
  ends: (cable) => cable.ends.map(rackKey),
  draggable: false,
  // The plan names a cable in its native title, so a run under a rack does not cover it with a card.
  hovered: false,
  card: (cable) => ({ title: cable.title, action: cable.url ? 'Click to open' : null }),
});

/** @type {Kind} */
export const DEVICE = Object.freeze({
  name: 'device',
  card: (device) => ({
    title: device.label,
    subtitle: `in ${device.rackName}`,
    notes: device.facts,
    action: 'Click to look inside its rack',
  }),
});

/** @type {Kind} */
export const SITE = Object.freeze({
  name: 'site',
  card: (site) => ({
    title: site.label,
    status: site.status,
    facts: site.facts,
    notes: site.links ? [`${site.links} circuit${site.links === 1 ? '' : 's'}`] : [],
    action: `Click to ${site.action.toLowerCase()}`,
  }),
});

/**
 * A circuit between two sites. A pinned card holds the link that opens it: a line is too thin to
 * make a click on it leave the page, so the click selects and the card holds the way in.
 * @type {Kind}
 */
export const CIRCUIT = Object.freeze({
  name: 'circuit',
  card: ({ link, a, z, pinned }) => ({
    title: link.cid,
    status: link.status,
    subtitle: `${a.label} → ${z.label}`,
    facts: link.facts,
    action: pinned ? 'Open the circuit' : 'Click to select',
    actionUrl: pinned ? link.url : null,
  }),
});

/** The kinds a plan draws as elements. */
export const PLAN_KINDS = Object.freeze([RACK, CABLE]);

const BY_NAME = new Map(PLAN_KINDS.map((kind) => [kind.name, kind]));

/** Every element a plan finds by its kind. */
export const ANY_KIND = '[data-lens-kind]';

/** The elements the layout editor moves, for a press that must not pan the plan. */
export const DRAGGABLE = PLAN_KINDS.filter((kind) => kind.draggable)
  .map((kind) => kind.selector)
  .join(', ');

/**
 * @param {Element} element
 * @returns {PlanKind | null}
 */
export function kindOf(element) {
  return BY_NAME.get(element.dataset.lensKind) || null;
}

/**
 * @typedef {object} PlanItem
 * @property {Element} element
 * @property {PlanKind} kind
 * @property {any} item
 * @property {string | null} key
 */

/**
 * Every object drawn inside `root`, read once: a page's elements do not change their data once drawn.
 * @param {ParentNode} root
 * @returns {PlanItem[]}
 */
export function itemsIn(root) {
  return Array.from(root.querySelectorAll(ANY_KIND)).flatMap(function (element) {
    const kind = kindOf(element);
    if (!kind) return [];
    const item = kind.read(element);
    return [{ element, kind, item, key: kind.key(item) }];
  });
}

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
    ].filter(Boolean),
    action: card.action || null,
  };
}
