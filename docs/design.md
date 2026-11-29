# Design

How the views behave alike, so a reader who learns one view can use the others. A new view, or a new object in a drawing, follows these rules.

## How a reader acts on a drawing

| The reader | What happens | Where |
|---|---|---|
| Hovers an object | A hover card names it, gives its facts, and ends with what a click does: "Click to look inside", "Click to select", "Click to trace", "Click to open the site". | Every view |
| Clicks a container | The click leads inside it: a site to its floor or rooms, a rack to the rack view, a container prefix to the map of what it holds, a prefix to its page. On the 3D floor, a device leads to its rack. | World map, floor plan, 3D floor, IP space |
| Clicks a free block | NetBox's form to add a prefix opens, with the block filled in, and the VRF of the container it lies in. | IP space |
| Clicks an object with nothing inside | The click selects it: a circuit, a device, a cable or a reservation. The rest of the drawing goes behind glass. | World map, rack view |
| Clicks the selected object again | Nothing changes: a click asks for a target state, never a toggle. | World map, rack view |
| Wants the page of a selected object | An "Open the …" link opens it: "Open the circuit" in the circuit's card, "Open the device" in the Port allocation header, "Open the reservation" in the reservation's card. A double click on a device opens it too. | World map, rack view |
| Holds Ctrl or Cmd while clicking something that opens a page | The page opens in a new tab, as a link does. A click that selects still only selects. | Every view |
| Clicks an empty spot, clicks outside the drawing, or presses Escape | The selection clears. Escape also clears the find box, which is the only thing it clears in the IP space, where nothing is selected. | World map, rack view, IP space |

## Words

- A link that leaves the drawing says "Open the" and the object: "Open the circuit", "Open the device".
- The last line of a hover card says "Click to" and what the click does.
- A link in a card header has the link colour, so it does not read as part of the qualifier beside it.
