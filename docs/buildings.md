# Buildings and storeys

A site of several buildings is drawn as a set of plans, one inside the other: the site plan shows the buildings, the section of a building shows its storeys, the plan of a storey shows its rooms, and a room shows its racks. Each plan draws the next level down as areas, coloured by what is in them, and a click on an area opens its own plan. The site page files every plan by building and by storey.

The pictures on this page show a campus of four buildings, Alpha to Delta, each with its storeys and its halls.

## The site page

The **Spatial Lens** tab of a site shows each floor as a card with its figures and a thumbnail. With floor levels set (see [Setting it up](#setting-it-up)), the cards are filed the way the locations are: the plans bound to the site first, then each building with its section and its storeys from the top down, and on each storey its plan beside its rooms. A location has the same tab on its own page, with the floors inside it.

![The Spatial Lens tab of the Northbridge Campus site, at the Level 1 and Level 0 storeys of Alpha: on each row the plan of the storey with its rooms outlined, then the card of each hall with its rack, device, space and power figures above a thumbnail of its racks; the thumbnail of Hall A1 shows Cage 1 outlined among the racks](images/buildings-site.png)

The toolbar of the site page colours the racks, so the areas on a thumbnail stay plain: a coloured building beside coloured racks would read as the same colouring. Open a plan to see its areas coloured.

## A plan of buildings or storeys

A floor with areas and no racks, such as a site plan, a section or the plan of a storey, is coloured by its areas. Each area is filled with its reading:

| Colouring | What an area shows |
|---|---|
| **Space** | How full the racks are, in the location and in every location under it |
| **Power** | The allocated draw against the capacity of the feeds, for the same racks |
| **Status** | The status of the location, in the colour NetBox gives it |
| **Tenant** | Who the location belongs to |

The plan opens on **Space**, the `default_location_colouring` setting. When the default has no reading for any area, the plan opens on the first colouring that has one, and says so under the toolbar: "Space has no data on this floor." A colouring named in the URL (`?colour=status`) is kept as it is.

![The campus plan coloured by Space: Alpha and Charlie in amber for 50 to 74% used, Bravo in green for under 50%, Delta grey and dashed for no data, the legend counting each band, and the hover card of Bravo reading 31% used, 2793U free of 4032, with its 96 racks, 6 floors, its tenant and "Click to look inside"](images/buildings-plan.png)

A hover on an area shows its card: the reading, the racks and floors inside it, and its tenant. A click opens the plan of that location, or its **Spatial Lens** tab when it has several plans or none. The find box matches an area by name, and a click on a legend band keeps only its areas lit.

## Areas among racks

A room can hold smaller locations too, such as a cage or a suite. Place them on the room's floor and they are drawn under the racks as outlines. The outline wears the location colouring with the same name as the rack colouring: **Space** and **Power** outline the area in its own reading, and **Cooling**, **Role** and **Redundancy**, which have no location colouring of that name, leave it plain. The hover card and the click work as on a plan.

![Hall A1 in 2D coloured by Space: 40 racks in red and orange, Cage 1 outlined in red around the first two rows, and its hover card reading 94% used, 26U free of 420, with its 10 racks and "Click to look inside"](images/buildings-room.png)

## Setting it up

### 1. Give each storey a floor level

NetBox has no type on a location, so the plugin reads storeys from a custom field. Add a decimal custom field on **DCIM > Location**, such as `floor_level`, and name it in the `floor_level_field` setting:

```python
PLUGINS_CONFIG = {
    'netbox_spatial_lens': {
        'floor_level_field': 'floor_level',
    },
}
```

Give each storey its level: 0 for the ground floor, 1 for the floor above, -1 for the first basement. A location with a level is a storey, and the root location above it is its building. A root location with a level is a storey with no building. A site whose locations have no level keeps the site page as one grid.

### 2. Draw a floor for each plan

Add a floor (**Spatial Lens > Floors > Add**) for each plan you want, and bind it to what it draws:

- the site plan: bind it to the site;
- the section of a building: bind it to the building's location;
- the plan of a storey: bind it to the storey's location;
- a room: bind it to the room's location, as for any floor.

Give each floor its real width and depth, and add its drawing as a background layer, calibrated in the layout editor.

### 3. Put the locations on the plans

Open a floor and choose **Edit layout**. The **Locations** panel lists the next level down that is not on the plan yet: the buildings of the site on a floor bound to the site, and the locations directly under the floor's location on any other floor.

![The layout editor of the Alpha Level 0 plan: Hall A1 selected with a red outline and a handle on each of its four corners, Hall A2, Network room, Offices and Security placed, and the Locations panel offering Staging](images/buildings-editor.png)

1. Pick a location in the panel, then click the plan to put it down. Escape cancels.
2. Drag the area to move it, and drag a corner to reshape it.
3. Double-click an edge to add a corner, and double-click a corner to take it away.
4. **Remove** takes the selected area off the plan and back to the panel.
5. **Save** writes every change. Nothing is written before.

The rules for an outline, and the REST API to place locations from a script, are in [Extending](extending.md#read-a-floor-through-the-rest-api).

The **Locations** panel needs `change` on `netbox_spatial_lens.locationplacement`, with `add` to put a location down and `delete` to take a saved one off. The **Edit layout** tab itself needs `change` on `netbox_spatial_lens.rackplacement`. [Permissions](permissions.md) has the details, and what a reader who may not view a location sees.

## Settings

| Setting | Default | What it does |
|---|---|---|
| `floor_level_field` | `''` | The location custom field that holds the floor level |
| `builtin_location_colourings` | `True` | Which built-in colourings colour the areas: `True`, `False`, or a list from `'space'`, `'power'`, `'status'`, `'tenant'` |
| `default_location_colouring` | `'space'` | The colouring a plan with no racks opens on |

[Configuration](configuration.md) describes every setting. To colour areas by your own data, register a colouring at `Level.LOCATIONS`, as [Extending](extending.md#the-levels) shows.
