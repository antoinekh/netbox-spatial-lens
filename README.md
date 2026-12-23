<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg" />
    <img src="docs/images/logo.svg" width="460" alt="netbox spatial lens" />
  </picture>
  <p><strong>Your estate through one lens: world, floor and rack, drawn from NetBox and recoloured by what you need to see</strong></p>
  <p>world &bull; site &bull; floor &bull; rack</p>
  <img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License" />
  <img src="https://img.shields.io/badge/NetBox-%3E%3D%204.7.0%2C%20%3C%204.8-00857d" alt="NetBox compatibility" />
  <img src="https://img.shields.io/badge/python-%3E%3D%203.12-blue" alt="Python version" />
  <p>
    <strong><a href="docs/">Documentation</a></strong> |
    <strong><a href="COMPATIBILITY.md">Compatibility</a></strong> |
    <strong><a href="docs/configuration.md">Configuration</a></strong> |
    <strong><a href="docs/permissions.md">Permissions</a></strong> |
    <strong><a href="docs/extending.md">Extending</a></strong> |
    <strong><a href="CHANGELOG.md">Changelog</a></strong>
  </p>
</div>

A lens does two things to what you point it at: it brings one place into focus, and it filters what you see there. That is what this is for a network. The world map, the floor plan and the rack in 3D are the same estate at three focal lengths, one click apart, and every one of them recolours on demand by whatever you came to find out.

A NetBox plugin. NetBox knows a rack's height, footprint, power feeds and cooling capability. It does not know where the rack stands in the room, and it will not colour a room by any of those values. This draws the room and colours it.

https://github.com/user-attachments/assets/15360e00-abfa-40f1-a338-959fd32c0023

<p align="center">
  <a href="#what-it-does">What it does</a> |
  <a href="#getting-started">Getting started</a> |
  <a href="#documentation">Documentation</a>
</p>

## What it does

**World → site → floor → rack**, one click each way. Every drawing has a stat strip above it and a legend that filters it, and downloads as an image with its legend.

### The world map

Sites on a globe, sized by rack count and coloured by **group**, **status**, **tenant** or **region**, with the circuits between them coloured by **provider**, **type**, **status** or **tenant**. The two legends and the **Sites** and **Circuits** finders narrow the map. It needs WebGL and MapLibre, which loads from a CDN by default or from your own copy; tiles are optional.

![A globe with sites in North America and Europe, circuits drawn as great circles across the Atlantic, two legends naming the site groups and the circuit providers, and a row of buttons for each: Sites by group, status, tenant or region, and Circuits by provider, type, status or tenant](docs/images/world.png)

### The site

Every room in the site as a small plan with its own figures, on a tab of NetBox's site page. Give the storeys a floor level in a location custom field, named in the `floor_level_field` setting, and the rooms are filed the way the locations are: the site's own plans first, then each building with its storeys from the top down. Each location has the same tab on its own page, and the way up names the locations on every floor and rack.

![The MDF site drawn as four rooms side by side, each with its rack, device, space and power figures above a thumbnail of its real floor plan](docs/images/site.png)

### The floor

The room in 3D, every rack a cabinet at its real position, rotation and height, coloured by **power**, **cooling**, **space**, **role** or **redundancy**, with the reading rising up its doors and the cable runs arcing over the tops, faint until you hover a rack. Look from the top, at three quarters or from the side, and switch from **Cabinets** to **Devices** to see every rack open with its real devices and their front and rear images. Switch to **2D** for the plan over a scanned drawing, with zoom. Both views share a sortable rack table. Find racks by name or asset tag, narrow them by tag or custom field, and place them in the layout editor.

![A 20.7 by 13.2 metre data hall of 80 cabinets in eight rows of ten, two blocks of four rows either side of a central aisle, their roofs and doors coloured by how full they are, the cable runs resting faint over the room, the two uplinks of rack E05 lit as it is hovered, and its hover card naming what it is cabled to](docs/images/floor-3d.png)

![The same hall of 80 racks in the Devices view: every cabinet open with its real devices, roofs coloured by rack role, and the hover card of one switch naming its rack, type and unit](docs/images/floor-devices.png)

![The hall in the Devices view with "c" in the find box: the ten racks of row C stand out with their devices and every other rack fades, and the hover card of one switch in C08](docs/images/floor-devices-find.png)

![The layout editor with the architect plan of the hall being calibrated: a frame with four corner handles round the drawing, two points set on the wall of the loading bay, and the Background layers panel with the opacity, the rotation, Set scale and the distance between the two points, 5.45 metres](docs/images/calibrate.png)

### The rack

The cabinet in 3D, with the real front and rear images of each device type, every cable run through the cable managers, and reserved and free units. Turn it, move it and zoom, or jump to the front, the rear or the side. Devices are coloured by **role**, **status**, **tenant**, **cabling**, **power** or **redundancy**: which devices reach only one power feed. Find devices by name or asset tag, and narrow them by tag or custom field. It needs WebGL and Three.js, which loads from a CDN by default or from your own copy.

![Rack C04, a 48U cabinet of 49 devices seen from behind and to the side, the switches wearing their real rear panels, the data cables dressed up one cable manager and the power leads up the other, and the two uplinks leaving through the roof, beside the port allocation and cabling panels](docs/images/rack.png)

### On every level

In the rack, click a cable, or a row of the cabling list, to trace it end to end, through patch panels and out to a provider, or along a power chain from socket to feed. On the floor, a cable leaving the room opens the cable, or the circuit it reaches.

## Getting started

Install it like any NetBox plugin: `pip install netbox-spatial-lens`, add `netbox_spatial_lens` to `PLUGINS`, and migrate. It also works inside [netbox-branching](https://github.com/netboxlabs/netbox-branching) branches.

### Your first floor

1. **Draw the room:** **Spatial Lens > Floors > Add**. Give its width and depth, and bind it to a **site** (one room) or a **location** (several rooms).
2. **Place the racks:** open the floor, choose **Edit layout**, then drag each rack from the list onto the plan and rotate it. Rack sizes come from NetBox.
3. **Look at it:** colour by power, cooling, space, role or redundancy, and click a rack to open it.

Optional: add a background plan (an image or a PDF) and put it to scale with **Calibrate** in the layout editor, and set site coordinates for the world map.

### Sites with several buildings

Draw a floor for the whole site, with its site plan as the background, and a floor for each building, with its section. In the layout editor, the **Locations** panel offers the next level down: the buildings of the site on the site plan, the storeys of a building on its section, the rooms of a storey on its plan. Put each one down where it is drawn and pull its corners to its outline. The plan then colours every building and every storey by what is in it, **space** or **power** of all the racks inside, or by its **status** or **tenant**. A hover on one says what is in it, and a click opens its floor. On the world map, the site then opens on its site plan. [Buildings and storeys](docs/buildings.md) walks through it with pictures.

For the development stack, the demo database, and the commands that populate it, see [docs/development.md](docs/development.md).

## Where the ideas come from

<details>
<summary>net3d, NetBox Labs Visual Explorer, netbox-floorplan-plugin and netbox-demo-data</summary>

- **[net3d](https://github.com/hervehildenbrand/net3d)**: the zoom-through navigation, cable tracing and power chains. Not its architecture, which is a standalone Node app reading the REST API from outside.
- **[NetBox Labs Visual Explorer](https://netboxlabs.com/docs/visual-explorer/floorplans/)**: the geometry model, one queryable row per placement. Its floorplan has no colourings, which is our reason to exist.
- **[netbox-floorplan-plugin](https://github.com/netbox-community/netbox-floorplan-plugin)**: read as a one-shot importer. Its plan is a Fabric.js blob with no coordinate columns, so a colouring over it would be a JSON walk per rack.
- **[netbox-demo-data](https://github.com/netbox-community/netbox-demo-data)**: what everything is tested against.

</details>

## Documentation

| | |
|---|---|
| [Compatibility](COMPATIBILITY.md) | Which NetBox versions each release supports |
| [Buildings and storeys](docs/buildings.md) | A site of several buildings: floor levels, plans of plans, and the areas they colour |
| [IP space](docs/ip-space.md) | The address space as a heat map, a feature in beta |
| [Configuration](docs/configuration.md) | Every setting, the features in beta, and a site with no internet access |
| [Extending](docs/extending.md) | Colouring from another plugin, filtering by custom fields, and the floor layout API |
| [Modules](docs/modules.md) | What each module and script holds |
| [Permissions](docs/permissions.md) | What to grant, and what each page reads |
| [Development](docs/development.md) | The dev stack, the demo database, and the commands that fill it |
| [Gotchas](docs/gotchas.md) | What NetBox and this stack do that is not obvious |
