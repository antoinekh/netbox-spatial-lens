# Design

How the views behave alike, so a reader who learns one view can use the others. A new view, or a new object in a drawing, follows these rules.

## How a reader acts on a drawing

| The reader | What happens | Where |
|---|---|---|
| Hovers an object | A hover card names it, gives its facts, and ends with what a click does: "Click to look inside", "Click to select", "Click to trace", "Click to open the site". | Every view |
| Clicks a container | The click leads inside it: a site to its site plan where one plan of the site's own draws its buildings, otherwise to its floor or rooms; an area to the floor drawn of its location, or to the location's tab where it has several or none; a rack to the rack view; a container prefix to the map of what it holds, a prefix to its page. On the 3D floor, a device leads to its rack. | World map, floor plan, 3D floor, IP space |
| Clicks a free block | NetBox's form to add a prefix opens, with the block filled in, and the VRF of the container it lies in. | IP space |
| Clicks an object with nothing inside | The click selects it: a circuit, a device, a cable or a reservation. The rest of the drawing goes behind glass. | World map, rack view |
| Clicks the selected object again | Nothing changes: a click asks for a target state, never a toggle. | World map, rack view |
| Wants the page of a selected object | An "Open the …" link opens it: "Open the circuit" in the circuit's card, "Open the device" in the Port allocation header, "Open the reservation" in the reservation's card. A double click on a device opens it too. | World map, rack view |
| Holds Ctrl or Cmd while clicking something that opens a page | The page opens in a new tab, as a link does. A click that selects still only selects. | Every view |
| Clicks an empty spot, clicks outside the drawing, or presses Escape | The selection clears. Escape also clears the find box, the picked bands and the ticked rows, which is all it does in the IP space, where nothing is selected. | World map, rack view, IP space |

## What a page keeps

A reload and a link copied from the address bar open a drawing as the reader left it, and so does a link that carries the hash (`data-lens-keep-state`): another colouring, and in the IP space another VRF and the way into a container and back. What the reader has narrowed it to lives in the URL hash: the picked bands, the ticked finders, the find box, 2D or 3D, the names, the camera in 3D (a preset by its name, a view turned by hand by where the camera stands) and the zoom of the 2D plan. A new script that holds such a choice keeps it there too, through the view state its page's entry hands it (`state.js`).

## Words

- A link that leaves the drawing says "Open the" and the object: "Open the circuit", "Open the device".
- The last line of a hover card says "Click to" and what the click does.
- A link in a card header has the link colour, so it does not read as part of the qualifier beside it.
