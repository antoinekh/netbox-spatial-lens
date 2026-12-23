// The kinds of drawn objects against stand-in elements and scene entries, so they run without a page.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { cardHtml, cardLines } from '../../static/netbox_spatial_lens/cards.js';
import { CABLE, CIRCUIT, itemsIn, kindOf, PREFIX, RACK } from '../../static/netbox_spatial_lens/kinds.js';

/** A stand-in element: its data attributes, its native title, and the link it sits in. */
function element(dataset, { title = '', href = null } = {}) {
  return {
    dataset,
    querySelector: (selector) => (selector === 'title' && title ? { textContent: title } : null),
    closest: (selector) => (selector === 'a[href]' && href ? { getAttribute: () => href } : null),
  };
}

const RACK_ELEMENT = element({
  lensKind: 'rack',
  rackId: '7',
  name: 'R<1>',
  assetTag: 'TAG-7',
  band: 'high',
  colour: '#123456',
  value: '38%',
  facts: '[["Role","Core"],["Devices","4"]]',
});

test('an element is of the kind its data-lens-kind names, and of none without one', () => {
  assert.equal(kindOf(RACK_ELEMENT), RACK);
  assert.equal(kindOf(element({ lensKind: 'cable' })), CABLE);
  assert.equal(kindOf(element({ lensKind: 'nothing' })), null);
  assert.equal(kindOf(element({})), null);
});

test('a rack is read from its element and found by its name or its asset tag', () => {
  const rack = RACK.read(RACK_ELEMENT);
  assert.equal(RACK.key(rack), 'rack:7');
  assert.deepEqual(RACK.findBy(rack), ['R<1>', 'TAG-7']);
  assert.deepEqual(RACK.ends(rack), []);
});

test('a rack in the room reads as the same item as on the plan, and wears the same card', () => {
  const scene = {
    id: 7,
    name: 'R<1>',
    assetTag: 'TAG-7',
    colour: '#123456',
    value: '38%',
    facts: [
      ['Role', 'Core'],
      ['Devices', '4'],
    ],
    estimated: false,
  };
  const inRoom = RACK.fromScene(scene);
  const onPlan = RACK.read(RACK_ELEMENT);
  assert.equal(RACK.key(inRoom), RACK.key(onPlan));
  assert.deepEqual(RACK.card(inRoom), RACK.card(onPlan));
});

test('a rack whose facts are not JSON is read without them', () => {
  const rack = RACK.read(element({ lensKind: 'rack', rackId: '8', name: 'R8', facts: 'not json' }));
  assert.deepEqual(rack.facts, []);
});

test('a cable joins the racks its element names, is found by nothing, and wears its title and its link', () => {
  const run = CABLE.read(element({ lensKind: 'cable', rackA: '1', rackB: '2' }, { title: 'R1 – R2 · 3 cables' }));
  const exit = CABLE.read(element({ lensKind: 'cable', rackId: '3' }, { title: 'To ISP', href: '/circuits/1/' }));
  assert.deepEqual(CABLE.ends(run), ['rack:1', 'rack:2']);
  assert.deepEqual(CABLE.ends(exit), ['rack:3']);
  assert.deepEqual(CABLE.findBy(run), []);
  assert.deepEqual(CABLE.card(run), { title: 'R1 – R2 · 3 cables', action: null });
  assert.deepEqual(CABLE.card(exit), { title: 'To ISP', action: 'Click to open' });
});

test('a run and an exit in the room read as the same items as on the plan', () => {
  const run = { label: 'R1 – R2 · 3 cables', rackIds: [1, 2] };
  const exit = { title: 'To ISP', url: '/circuits/1/', rackId: 3 };
  assert.deepEqual(CABLE.fromRun(run), { ends: ['1', '2'], title: 'R1 – R2 · 3 cables', url: null });
  assert.deepEqual(CABLE.fromExit(exit), { ends: ['3'], title: 'To ISP', url: '/circuits/1/' });
});

test('the items of a part of the page are read once, with what their kind says of them', () => {
  const cableElement = element({ lensKind: 'cable', rackA: '7', rackB: '9' }, { title: 'R7 – R9' });
  const root = { querySelectorAll: () => [RACK_ELEMENT, cableElement, element({ lensKind: 'nothing' })] };
  const items = itemsIn(root);
  assert.deepEqual(
    items.map(({ element, key, findBy, ends, hovered }) => [element, key, findBy, ends, hovered]),
    [
      [RACK_ELEMENT, 'rack:7', ['R<1>', 'TAG-7'], [], true],
      [cableElement, null, [], ['rack:7', 'rack:9'], false],
    ]
  );
  assert.deepEqual(items[1].card(), { title: 'R7 – R9', action: null });
});

test('a card escapes every text it shows, so a name typed with markup stays text', () => {
  const html = cardHtml({ ...RACK.card(RACK.read(RACK_ELEMENT)), facts: [['Provider', 'AT&T']] });
  assert.match(html, /<strong>R&lt;1&gt;<\/strong>/);
  assert.match(html, /<td>AT&amp;T<\/td>/);
  assert.doesNotMatch(html, /<1>|AT&T/);
});

test('a pinned circuit card holds the link that opens it, and an unpinned one asks for a click', () => {
  const circuit = {
    link: { cid: 'C-1', status: 'Active', facts: [], url: '/circuits/circuits/1/' },
    a: { label: 'Paris' },
    z: { label: 'Lyon' },
  };
  assert.match(
    cardHtml(CIRCUIT.card({ ...circuit, pinned: true })),
    /<a class="lens-card__action" href="\/circuits\/circuits\/1\/">/
  );
  assert.doesNotMatch(cardHtml(CIRCUIT.card({ ...circuit, pinned: false })), /<a /);
});

test('a card on a 3D stage is its title, then its reading, facts and notes as lines', () => {
  const rack = RACK.fromScene({
    id: 7,
    name: 'R1',
    assetTag: '',
    colour: '',
    value: '38%',
    facts: [['Role', 'Core']],
    estimated: true,
  });
  assert.deepEqual(cardLines(RACK.card(rack)), {
    title: 'R1',
    lines: ['38%', 'Role: Core', 'Footprint estimated'],
    action: 'Click to look inside',
  });
});

const PREFIX_DATA = {
  lensKind: 'prefix',
  name: '10.0.0.0/24',
  value: '38.0% used',
  colour: '#123456',
  facts: '[["Addresses","256"]]',
  action: 'Click to open the prefix',
};

test('a prefix is read from its element, and a free block has no reading', () => {
  assert.deepEqual(PREFIX.card(PREFIX.read(element(PREFIX_DATA))), {
    title: '10.0.0.0/24',
    reading: { value: '38.0% used', colour: '#123456' },
    facts: [['Addresses', '256']],
    action: 'Click to open the prefix',
  });
  const free = PREFIX.card(PREFIX.read(element({ ...PREFIX_DATA, value: '', colour: '', action: '' })));
  assert.equal(free.reading, null);
  assert.equal(free.action, null);
});

test('a prefix whose template left an attribute out names it', () => {
  for (const name of ['name', 'value', 'colour', 'facts', 'action']) {
    const { [name]: _, ...rest } = PREFIX_DATA;
    assert.throws(() => PREFIX.read(element(rest)), new RegExp(`data-${name}`));
  }
});
