"""A feature in beta is off, and nowhere to be found, until the `beta_features` setting names it."""

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from ipam.models import Prefix
from utilities.testing import create_test_user

from netbox_spatial_lens import SpatialLensConfig
from netbox_spatial_lens.beta import BetaFeature, is_enabled, warn_of_unknown_names
from netbox_spatial_lens.navigation import menu_groups
from netbox_spatial_lens.tests.base import lens_settings

HEATMAP = BetaFeature.IPAM_HEATMAP
# The setting as an installed plugin has it, whatever the stack that runs the tests turns on.
as_installed = lens_settings(beta_features=SpatialLensConfig.default_settings['beta_features'])


def links() -> dict[str, str]:
    """The text of each menu item, by the view it opens."""
    return {item.link: str(item.link_text) for _, items in menu_groups() for item in items}


@as_installed
class SettingTest(SimpleTestCase):
    def test_every_beta_feature_is_off_by_default(self):
        self.assertEqual(SpatialLensConfig.default_settings['beta_features'], [])
        for feature in BetaFeature:
            self.assertFalse(is_enabled(feature), feature)

    def test_a_named_feature_is_on(self):
        with lens_settings(beta_features=['ipam-heatmap']):
            self.assertTrue(is_enabled(HEATMAP))
        with lens_settings(beta_features=None):
            self.assertFalse(is_enabled(HEATMAP))

    def test_a_name_written_without_its_list_is_on(self):
        with (
            lens_settings(beta_features='ipam-heatmap'),
            self.assertNoLogs('netbox.plugins.netbox_spatial_lens.beta', 'WARNING'),
        ):
            warn_of_unknown_names()
            self.assertTrue(is_enabled(HEATMAP))

    def test_an_unknown_name_is_logged_and_changes_nothing(self):
        with (
            lens_settings(beta_features=['ipam-heatmap', 'ipam-heatmpa']),
            self.assertLogs('netbox.plugins.netbox_spatial_lens.beta', 'WARNING') as logs,
        ):
            warn_of_unknown_names()
            self.assertTrue(is_enabled(HEATMAP))
        self.assertEqual(len(logs.output), 1)
        self.assertIn('"ipam-heatmpa"', logs.output[0])

    def test_known_names_log_nothing(self):
        with (
            lens_settings(beta_features=['ipam-heatmap']),
            self.assertNoLogs('netbox.plugins.netbox_spatial_lens.beta', 'WARNING'),
        ):
            warn_of_unknown_names()


@as_installed
class MenuTest(SimpleTestCase):
    LINK = 'plugins:netbox_spatial_lens:ip_space'

    def test_the_ip_space_is_in_the_menu_only_when_named(self):
        self.assertNotIn(self.LINK, links())
        self.assertNotIn('Addressing', [label for label, _ in menu_groups()])
        with lens_settings(beta_features=['ipam-heatmap']):
            self.assertIn(self.LINK, links())

    def test_its_link_wears_the_badge_and_no_other_does(self):
        with lens_settings(beta_features=['ipam-heatmap']):
            badged = [link for link, text in links().items() if 'badge' in text]
            self.assertEqual(badged, [self.LINK])
            self.assertIn('>Beta</span>', links()[self.LINK])


@as_installed
class PageTest(TestCase):
    def setUp(self):
        user = create_test_user()
        user.is_superuser = True
        user.save()
        self.client.force_login(user)
        Prefix.objects.create(prefix='10.0.0.0/16', status='container')

    def pages(self):
        url = reverse('plugins:netbox_spatial_lens:ip_space')
        return [self.client.get(url), self.client.get(url, {'root': '10.0.0.0/16'})]

    def test_the_address_answers_404_until_the_feature_is_named(self):
        self.assertEqual([page.status_code for page in self.pages()], [404, 404])

    def test_the_overview_and_a_map_say_they_are_in_beta(self):
        with lens_settings(beta_features=['ipam-heatmap']):
            for page in self.pages():
                self.assertContains(page, 'IP space is in beta')
