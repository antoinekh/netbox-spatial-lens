// The kinds of drawn objects against stand-in elements and scene entries; each card is the one the page drew before kinds existed.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { cardHtml, cardLines } from '../../static/netbox_spatial_lens/cards.js';
import { CABLE, CIRCUIT, DEVICE, itemsIn, kindOf, RACK, SITE } from '../../static/netbox_spatial_lens/kinds.js';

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

test('a rack without facts or a reading is read without them', () => {
  const rack = RACK.read(element({ lensKind: 'rack', rackId: '8', name: 'R8', facts: 'not json' }));
  assert.deepEqual(rack.facts, []);
  assert.equal(
    cardHtml(RACK.card(rack)),
    '<div class="lens-card__head"><strong>R8</strong></div><div class="lens-card__action">Click to look inside</div>'
  );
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

test('the plan card of a rack is the one the plan drew before', () => {
  assert.equal(
    cardHtml(RACK.card(RACK.read(RACK_ELEMENT))),
    '<div class="lens-card__head"><strong>R&lt;1&gt;</strong></div>' +
      '<div class="lens-card__reading"><span class="lens-swatch" style="background: #123456;"></span>38%</div>' +
      '<table class="lens-card__facts"><tr><th>Role</th><td>Core</td></tr><tr><th>Devices</th><td>4</td></tr></table>' +
      '<div class="lens-card__action">Click to look inside</div>'
  );
});

test('the 3D cards of a rack, a device, a run and an exit are the ones the room drew before', () => {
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
  const bare = RACK.fromScene({ id: 8, name: 'R2', assetTag: '', colour: '', value: '', facts: [], estimated: false });
  assert.deepEqual(cardLines(RACK.card(bare)), {
    title: 'R2',
    lines: [],
    action: 'Click to look inside',
  });
  assert.deepEqual(cardLines(DEVICE.card(DEVICE.fromScene({ label: 'sw1', facts: ['Core switch', 'U12'] }, 'R1'))), {
    title: 'sw1',
    lines: ['in R1', 'Core switch', 'U12'],
    action: 'Click to look inside its rack',
  });
  assert.deepEqual(cardLines(CABLE.card(CABLE.fromRun({ label: 'R1 – R2 · 3 cables', rackIds: [1, 2] }))), {
    title: 'R1 – R2 · 3 cables',
    lines: [],
    action: null,
  });
  assert.deepEqual(cardLines(CABLE.card(CABLE.fromExit({ title: 'To ISP', url: '/circuits/1/', rackId: 3 }))), {
    title: 'To ISP',
    lines: [],
    action: 'Click to open',
  });
});

test('the cards of a site and of a circuit are the ones the map drew before', () => {
  const site = {
    label: 'Paris',
    status: 'Active',
    facts: [['Racks', '4']],
    links: 1,
    action: 'Open the floor',
  };
  assert.equal(
    cardHtml(SITE.card(site)),
    '<div class="lens-card__head"><strong>Paris</strong><span class="lens-card__status">Active</span></div>' +
      '<table class="lens-card__facts"><tr><th>Racks</th><td>4</td></tr></table>' +
      '<div class="lens-card__links">1 circuit</div>' +
      '<div class="lens-card__action">Click to open the floor</div>'
  );
  assert.equal(
    cardHtml(SITE.card({ ...site, status: '', facts: [], links: 2 })),
    '<div class="lens-card__head"><strong>Paris</strong></div>' +
      '<div class="lens-card__links">2 circuits</div>' +
      '<div class="lens-card__action">Click to open the floor</div>'
  );

  const circuit = {
    link: { cid: 'C-1', status: 'Active', facts: [['Provider', 'AT&T']], url: '/circuits/circuits/1/' },
    a: { label: 'Paris' },
    z: { label: 'Lyon' },
  };
  const head =
    '<div class="lens-card__head"><strong>C-1</strong><span class="lens-card__status">Active</span></div>' +
    '<div class="lens-card__links">Paris → Lyon</div>' +
    '<table class="lens-card__facts"><tr><th>Provider</th><td>AT&amp;T</td></tr></table>';
  assert.equal(
    cardHtml(CIRCUIT.card({ ...circuit, pinned: false })),
    `${head}<div class="lens-card__action">Click to select</div>`
  );
  assert.equal(
    cardHtml(CIRCUIT.card({ ...circuit, pinned: true })),
    `${head}<a class="lens-card__action" href="/circuits/circuits/1/">Open the circuit</a>`
  );
});
