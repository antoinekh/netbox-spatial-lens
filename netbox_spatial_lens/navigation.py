from django.utils.html import format_html
from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem

from netbox_spatial_lens.beta import BADGE, BetaFeature, is_enabled

floor_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:floor_list',
    link_text='Floors',
    permissions=['netbox_spatial_lens.view_floor'],
    buttons=(
        PluginMenuButton(
            link='plugins:netbox_spatial_lens:floor_add',
            title='Add',
            icon_class='mdi mdi-plus-thick',
            permissions=['netbox_spatial_lens.add_floor'],
        ),
    ),
)

placement_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:rackplacement_list',
    link_text='Rack placements',
    permissions=['netbox_spatial_lens.view_rackplacement'],
)

location_placement_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:locationplacement_list',
    link_text='Location placements',
    permissions=['netbox_spatial_lens.view_locationplacement'],
)

world_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:world',
    link_text='World map',
    permissions=['dcim.view_site'],
)

ip_space_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:ip_space',
    # NetBox writes the text in a flex row, which takes the space before the badge away.
    link_text=format_html('IP space <span class="ms-2">{}</span>', BADGE),
    permissions=['ipam.view_prefix'],
)

layer_item = PluginMenuItem(
    link='plugins:netbox_spatial_lens:floorlayer_list',
    link_text='Background layers',
    permissions=['netbox_spatial_lens.view_floorlayer'],
    buttons=(
        PluginMenuButton(
            link='plugins:netbox_spatial_lens:floorlayer_add',
            title='Add',
            icon_class='mdi mdi-plus-thick',
            permissions=['netbox_spatial_lens.add_floorlayer'],
        ),
    ),
)


def menu_groups() -> tuple[tuple[str, tuple[PluginMenuItem, ...]], ...]:
    """The groups of the menu, with a feature in beta only where the settings name it."""
    addressing = (('Addressing', (ip_space_item,)),) if is_enabled(BetaFeature.IPAM_HEATMAP) else ()
    return (
        ('Estate', (world_item,)),
        *addressing,
        ('Floor plans', (floor_item, placement_item, location_placement_item, layer_item)),
    )


menu = PluginMenu(label='Spatial Lens', groups=menu_groups(), icon_class='mdi mdi-layers-search')
