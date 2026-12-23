/*
 * The kinds of object the drawings show: what each is, how a page finds it, what the find box
 * matches it on, which others it joins, and what hovering it shows.
 *
 * The plan, the editor, the zoom and the 3D room ask a kind rather than naming a class, so a new
 * kind of object on a floor, such as an area or a power panel, is one more entry here and an
 * element carrying `data-lens-kind`. Each kind has one item, which a plan reads from an element
 * and a 3D room makes from its scene, so a card is built from the same item in every drawing.
 */

import { requiredData } from 'lens/core';

/** @typedef {import('lens/cards').Card} Card */
/** @typedef {[string, string]} Fact */

/**
 * @typedef {object} RackItem
 * @property {string | null} id
 * @property {string} name
 * @property {string} assetTag
 * @property {string} value The colouring's reading, or ''.
 * @property {string} colour
 * @property {Fact[]} facts
 * @property {boolean} estimated
 */

/**
 * A cable run between two racks, or an exit that leaves the floor from one.
 * @typedef {object} CableItem
 * @property {string[]} ends The ids of the racks it joins.
 * @property {string} title
 * @property {string | null} url
 */

/**
 * A location laid out on a floor: a room, a cage or a zone.
 * @typedef {object} AreaItem
 * @property {string} name
 * @property {string} value The colouring's reading, or ''.
 * @property {string} colour
 * @property {Fact[]} facts
 */

/** @typedef {{ label: string, rackName: string, facts: string[] }} DeviceItem */
/** @typedef {import('contracts/map_config').MapNode} SiteItem */
/** @typedef {{ link: import('contracts/map_config').MapLink, a: SiteItem, z: SiteItem, pinned: boolean }} CircuitItem */

/**
 * A kind of object drawn on a canvas, which a page cannot query, so it is known by its card alone.
 * @template T
 * @typedef {object} Kind
 * @property {string} name
 * @property {(item: T) => Card} card
 */

/**
 * A kind of object drawn as page elements, each carrying `data-lens-kind`. `read` turns an
 * element into the item the other functions take. `key` names an item that others join, `findBy`
 * gives what the find box matches, and `ends` the keys of the items it joins. `draggable` is
 * whether the layout editor moves it, and `hovered` whether the plan shows its card on hover.
 * @template T
 * @typedef {Kind<T> & {
 *   selector: string,
 *   read: (element: Element) => T,
 *   key: (item: T) => string | null,
 *   findBy: (item: T) => string[],
 *   ends: (item: T) => string[],
 *   draggable: boolean,
 *   hovered: boolean,
 * }} PlanKind
 */

/**
 * @param {string | undefined} json
 * @returns {Fact[]}
 */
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

/**
 * @param {string | undefined} id
 * @returns {id is string}
 */
const isId = (id) => Boolean(id);

// The key a rack is joined by, which a cable names for each of its ends.
/** @param {string} id */
const rackKey = (id) => `rack:${id}`;

export const RACK = Object.freeze({
  name: 'rack',
  selector: '[data-lens-kind="rack"]',
  /** @type {(element: Element) => RackItem} */
  read: (element) => ({
    id: element.dataset.rackId ?? null,
    name: element.dataset.name || '',
    assetTag: element.dataset.assetTag || '',
    value: element.dataset.value || '',
    colour: element.dataset.colour || '',
    facts: readFacts(element.dataset.facts),
    estimated: false,
  }),
  /** @type {(rack: import('contracts/floor3d_config').FloorRack) => RackItem} */
  fromScene: (rack) => ({
    id: String(rack.id),
    name: rack.name,
    assetTag: rack.assetTag,
    value: rack.value,
    colour: rack.colour,
    facts: rack.facts,
    estimated: rack.estimated,
  }),
  /** @type {(rack: RackItem) => string | null} */
  key: (rack) => (rack.id == null ? null : rackKey(rack.id)),
  // A name or an asset tag: the label on the cabinet, or the sticker on its door.
  /** @type {(rack: RackItem) => string[]} */
  findBy: (rack) => [rack.name, rack.assetTag],
  ends: none,
  draggable: true,
  hovered: true,
  /** @type {(rack: RackItem) => Card} */
  card: (rack) => ({
    title: rack.name,
    reading: rack.value ? { value: rack.value, colour: rack.colour } : null,
    facts: rack.facts,
    notes: rack.estimated ? ['Footprint estimated'] : [],
    action: 'Click to look inside',
  }),
});

export const CABLE = Object.freeze({
  name: 'cable',
  selector: '[data-lens-kind="cable"]',
  // A run names its two racks, an exit the one rack it leaves, and the link round an exit opens it.
  /** @type {(element: Element) => CableItem} */
  read: (element) => ({
    ends: [element.dataset.rackA, element.dataset.rackB, element.dataset.rackId].filter(isId),
    title: element.querySelector('title')?.textContent || '',
    url: element.closest('a[href]')?.getAttribute('href') || null,
  }),
  /** @type {(run: Pick<import('contracts/floor3d_config').FloorRun, 'label' | 'rackIds'>) => CableItem} */
  fromRun: (run) => ({ ends: run.rackIds.map(String), title: run.label, url: null }),
  /** @type {(exit: Pick<import('contracts/floor3d_config').FloorExit, 'title' | 'url' | 'rackId'>) => CableItem} */
  fromExit: (exit) => ({ ends: [String(exit.rackId)], title: exit.title, url: exit.url || null }),
  // Nothing joins a cable, so it has no key.
  /** @type {(cable: CableItem) => string | null} */
  key: () => null,
  findBy: none,
  /** @type {(cable: CableItem) => string[]} */
  ends: (cable) => cable.ends.map(rackKey),
  draggable: false,
  // The plan names a cable in its native title, so a run under a rack does not cover it with a card.
  hovered: false,
  /** @type {(cable: CableItem) => Card} */
  card: (cable) => ({ title: cable.title, action: cable.url ? 'Click to open' : null }),
});

export const AREA = Object.freeze({
  name: 'area',
  selector: '[data-lens-kind="area"]',
  /** @type {(element: Element) => AreaItem} */
  read: (element) => ({
    name: element.dataset.name || '',
    value: element.dataset.value || '',
    colour: element.dataset.colour || '',
    facts: readFacts(element.dataset.facts),
  }),
  /** @type {(area: import('contracts/floor3d_config').FloorArea) => AreaItem} */
  fromScene: (area) => ({ name: area.name, value: area.value, colour: area.colour, facts: area.facts }),
  // No cable ends on an area, so nothing joins it by a key.
  /** @type {(area: AreaItem) => string | null} */
  key: () => null,
  /** @type {(area: AreaItem) => string[]} */
  findBy: (area) => [area.name],
  ends: none,
  draggable: false,
  hovered: true,
  /** @type {(area: AreaItem) => Card} */
  card: (area) => ({
    title: area.name,
    reading: area.value ? { value: area.value, colour: area.colour } : null,
    facts: area.facts,
    action: 'Click to look inside',
  }),
});

export const DEVICE = Object.freeze({
  name: 'device',
  /** @type {(device: Pick<import('contracts/floor_devices').SceneDevice, 'label' | 'facts'>, rackName: string) => DeviceItem} */
  fromScene: (device, rackName) => ({ label: device.label, rackName, facts: device.facts }),
  /** @type {(device: DeviceItem) => Card} */
  card: (device) => ({
    title: device.label,
    subtitle: `in ${device.rackName}`,
    notes: device.facts,
    action: 'Click to look inside its rack',
  }),
});

/** @type {Kind<SiteItem>} */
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
 * @type {Kind<CircuitItem>}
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

/**
 * A block of the IP space map: a prefix, or the free space between prefixes.
 * @typedef {object} PrefixItem
 * @property {string} name
 * @property {string} value Its usage, or ''.
 * @property {string} colour
 * @property {Fact[]} facts
 * @property {string} action What a click does, or ''.
 */

// Not a plan kind: the IP space map is its own page, so no plan finds a prefix among its racks.
export const PREFIX = Object.freeze({
  name: 'prefix',
  selector: '[data-lens-kind="prefix"]',
  /** @type {(element: Element) => PrefixItem} */
  read: (element) => ({
    name: requiredData(element, 'name'),
    value: requiredData(element, 'value'),
    colour: requiredData(element, 'colour'),
    facts: readFacts(requiredData(element, 'facts')),
    action: requiredData(element, 'action'),
  }),
  /** @type {(prefix: PrefixItem) => Card} */
  card: (prefix) => ({
    title: prefix.name,
    reading: prefix.value ? { value: prefix.value, colour: prefix.colour } : null,
    facts: prefix.facts,
    action: prefix.action || null,
  }),
});

/** @typedef {PlanKind<RackItem> | PlanKind<CableItem> | PlanKind<AreaItem>} AnyPlanKind */

/**
 * The kinds a plan draws as elements.
 * @type {readonly AnyPlanKind[]}
 */
const PLAN_KINDS = Object.freeze([RACK, CABLE, AREA]);

const BY_NAME = new Map(PLAN_KINDS.map((kind) => [kind.name, kind]));

/** Every element a plan finds by its kind. */
export const ANY_KIND = '[data-lens-kind]';

/** The elements the layout editor moves, for a press that must not pan the plan. */
export const DRAGGABLE = PLAN_KINDS.filter((kind) => kind.draggable)
  .map((kind) => kind.selector)
  .join(', ');

/**
 * @param {Element} element
 * @returns {AnyPlanKind | null}
 */
export function kindOf(element) {
  const name = element.dataset.lensKind;
  return (name && BY_NAME.get(name)) || null;
}

/**
 * An element of a plan, with what its kind says of the item read from it.
 * @typedef {object} PlanItem
 * @property {Element} element
 * @property {string | null} key
 * @property {string[]} findBy
 * @property {string[]} ends
 * @property {boolean} hovered
 * @property {() => Card} card
 */

/**
 * @param {Element} element
 * @param {PlanKind<unknown>} kind
 * @returns {PlanItem}
 */
function planItem(element, kind) {
  const item = kind.read(element);
  return {
    element,
    key: kind.key(item),
    findBy: kind.findBy(item),
    ends: kind.ends(item),
    hovered: kind.hovered,
    card: () => kind.card(item),
  };
}

/**
 * Every object drawn inside `root`, read once: a page's elements do not change their data once drawn.
 * @param {ParentNode} root
 * @returns {PlanItem[]}
 */
export function itemsIn(root) {
  return Array.from(root.querySelectorAll(ANY_KIND)).flatMap(function (element) {
    const kind = kindOf(element);
    return kind ? [planItem(element, kind)] : [];
  });
}
