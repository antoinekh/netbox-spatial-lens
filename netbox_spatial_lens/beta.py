"""
The features still in beta: each is off until the `beta_features` setting names it, and wears a
badge where it is on.
"""

import logging
from enum import Enum

from django.utils.safestring import mark_safe
from netbox.plugins import get_plugin_config

logger = logging.getLogger('netbox.plugins.netbox_spatial_lens.beta')

# Worn by the menu link of a feature in beta and by the banner on its pages.
BADGE = mark_safe('<span class="badge text-bg-warning">Beta</span>')


class BetaFeature(Enum):
    """The name of each feature in beta, as `beta_features` lists it."""

    IPAM_HEATMAP = 'ipam-heatmap'


def _named() -> list[str]:
    named = get_plugin_config('netbox_spatial_lens', 'beta_features') or []
    # One name written without its list would otherwise be read letter by letter.
    return [named] if isinstance(named, str) else list(named)


def is_enabled(feature: BetaFeature) -> bool:
    return feature.value in _named()


def warn_of_unknown_names() -> None:
    """
    Log the names in `beta_features` that no feature answers to: a typo, or a feature that has left
    beta. Neither stops NetBox from starting.
    """
    known = {feature.value for feature in BetaFeature}
    if unknown := [name for name in _named() if name not in known]:
        logger.warning('Unknown beta feature in beta_features: %s; skipped.', ', '.join(f'"{n}"' for n in unknown))
