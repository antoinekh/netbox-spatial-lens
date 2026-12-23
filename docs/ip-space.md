# IP space

> **Beta.** The page is off until you turn it on: add `'ipam-heatmap'` to [`beta_features`](configuration.md#features-in-beta) and restart NetBox. It may change, or go away, in a later release.

The IP space is a heat map of your addresses: where the free blocks are, which prefixes are almost full, and how the space is shared out. Open it from **Spatial Lens → Addressing → IP space**.

The page opens on every space as a card: each aggregate, then each prefix that is in no aggregate and in no other prefix, with its small map, the share allocated to prefixes and its largest free block. Click a card to open its map.

![The IP space overview: one card for each of 10.0.0.0/8, 100.64.0.0/10, 172.16.0.0/12 and 192.168.0.0/16, each naming the VRF it opens on, with the share allocated, the largest free block and a small map of the space](images/ip-space-overview.png)

![The IP space of 10.112.0.0/15: two /17 containers on the left, the second one filled with the /24s of the branch offices in pale green, a free /16 on the right in white, and the hover card of 10.112.128.0/17 reading 40.6% used, Container, DM branch offices, "Click to look inside"](images/ip-space.png)

## Reading the map

- **Place and size are real.** Every block sits at its place in the address space and covers an area in proportion to its size, along a Hilbert curve. Blocks side by side on the map are side by side in the space, a /24 is a quarter of a /22, and a free /20 shows as a hole of that size.
- **White is free:** the addresses in no prefix that holds addresses.
- **An outline is a container.** What it holds is drawn inside it, and its empty part is white like any free space. Grey inside a container is space taken by prefixes too small to draw at this level.
- **A coloured block is a prefix**, filled from the bottom to how full it is. Under **Usage**, its colour is its usage band, so a nearly full prefix stands out in red. A prefix inside another prefix is drawn as an outline on top of it.
- **A hover card** gives each block's facts and what a click does. A label is written on a block where it fits.

Usage is counted as NetBox counts it: a container by the addresses its child prefixes in the same VRF cover, any other prefix by its IP addresses and the utilised IP ranges that lie wholly inside it, each address counted once, and a prefix marked utilised is full. A reader without permission to view IP addresses and IP ranges sees **Usage unknown** in grey instead of a figure, since a count of what they may see would read as an empty prefix.

## Getting around

- **Click a container** to look inside it, and use the crumbs at the top left to come back out, up to **IP space** and its cards.
- **Click a prefix** to open its NetBox page, and **click a free block** to add a prefix there.
- **Ctrl or Cmd + click** opens any of these in a new tab.

The figures above the map give the size of the space, the share allocated to prefixes, the largest free block and the fullest prefix. An IPv6 count too long to read is written as a power of two, such as 2⁹⁶.

## One VRF at a time

Two VRFs may use the same addresses, so a map draws one VRF: the menu after the crumbs names it and lists the VRFs with prefixes in the space, with a count each. A space opens on the VRF with the most prefixes in it. A click on a container keeps the VRF, and a free block's **Add** link fills it in.

## Colouring and narrowing

**Colour by** colours the prefixes by **Usage**, **Status**, **Role** or **Mark utilized**. In every mode the fill level still shows how full each prefix is.

The map narrows the way the other views do, without reloading the page:

- **The legend** in the right column is a filter: click a band to keep only those prefixes, click it again to let go.
- **Role** and **Status** list what the map holds, with a count each, to tick.
- **The find box** keeps the prefixes whose address or description holds what you type.

A container, or a prefix that holds others, still opens on a click when it is left out, since what you look for can lie inside it. The map of the container keeps what you narrowed to, and so does the way back up. A band or a tick the new map has none of is let go, and a click on a container that your search found leaves the search behind.

Escape clears all three. What you narrow to stays in the address, so a reload or a shared link keeps it. Another VRF keeps it too, and another **Colour by** keeps all but the picked bands, which belong to the old colouring.

![10.112.128.0/17 coloured by role, with Management ticked in the Role finder: the /28 management prefixes of the branch offices stand out in pink, and everything else turns grey](images/ip-space-role.png)

## Finding a free block

**Largest free blocks** lists the biggest free blocks of the space on the map, small ones included, with an **Add** link to NetBox's form. The same link is behind a click on a free block. The form opens with the block filled in, and with the VRF of the map.

![The 10.112.132.0/22 of a branch office: three /24s and a /28 in pale green, the free blocks around them in white, and the card of the free 10.112.132.128/25 reading 128 addresses, "Click to add a prefix here"](images/ip-space-free.png)

## Limits

- **A block too small to see** at the current level is left out and shows through what holds it. Click into its container to see it. The side lists still count it.
- **Fullest prefixes** lists the prefixes at 1% or more, so an IPv6 /64, which never reaches it, is not listed.
