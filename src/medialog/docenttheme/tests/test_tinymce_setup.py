# -*- coding: utf-8 -*-
"""What the theme does to a site's existing editor settings.

No Plone layer: the function only reads and writes one registry record,
so a dict standing in for the registry exercises the whole of it and the
tests stay fast.
"""
from medialog.docenttheme.tinymce_setup import EXTRAS_URL
from medialog.docenttheme.tinymce_setup import MENTIONS_URL
from medialog.docenttheme.tinymce_setup import fix_mentions_plugin

import json
import unittest


class FakeRecord(object):
    def __init__(self, value):
        self.value = value


class FakeRegistry(object):
    """Enough of plone.registry for this: records[name].value and [name] = x."""

    def __init__(self, other_settings=None):
        self.records = {}
        if other_settings is not None:
            self.records['plone.other_settings'] = FakeRecord(other_settings)

    def __getitem__(self, name):
        return self.records[name].value

    def __setitem__(self, name, value):
        self.records[name].value = value

    def plugins(self):
        return json.loads(
            self.records['plone.other_settings'].value)['external_plugins']


class TestFixMentionsPlugin(unittest.TestCase):

    def test_replaces_the_plugin_that_left_the_build(self):
        registry = FakeRegistry(json.dumps({'external_plugins': {
            'mentions_autocomplete':
                # The dead URL this upgrade exists to replace. It has to
                # be spelled out here - a migration test cannot assert
                # what it migrates from without naming it.
                '/++plone++medialog.notifications/tiny_mce/plugins/index.js',
        }}))
        fix_mentions_plugin(registry)
        self.assertEqual(registry.plugins(),
                         {'DocentIMS_Mentions': MENTIONS_URL})

    def test_leaves_the_admins_other_settings_alone(self):
        registry = FakeRegistry(json.dumps({
            'external_plugins': {'docentextras': EXTRAS_URL},
            'browser_spellcheck': True,
        }))
        fix_mentions_plugin(registry)
        data = json.loads(registry.records['plone.other_settings'].value)
        self.assertTrue(data['browser_spellcheck'])
        self.assertEqual(data['external_plugins']['docentextras'], EXTRAS_URL)
        self.assertEqual(data['external_plugins']['DocentIMS_Mentions'],
                         MENTIONS_URL)

    def test_runs_twice_without_changing_anything_the_second_time(self):
        registry = FakeRegistry(json.dumps({'external_plugins': {}}))
        fix_mentions_plugin(registry)
        once = registry.records['plone.other_settings'].value
        fix_mentions_plugin(registry)
        self.assertEqual(registry.records['plone.other_settings'].value, once)

    def test_copes_with_a_site_that_has_no_other_settings_yet(self):
        registry = FakeRegistry()
        fix_mentions_plugin(registry)  # must not raise
        self.assertEqual(registry.records, {})

    def test_copes_with_a_record_holding_something_that_is_not_json(self):
        registry = FakeRegistry('not json at all')
        fix_mentions_plugin(registry)
        self.assertEqual(registry.plugins(),
                         {'DocentIMS_Mentions': MENTIONS_URL})


class TestThemeInstallKeepsEditorSettings(unittest.TestCase):
    """Installing the theme must not undo what a site already has.

    The build activates the theme last, and a reinstall runs the same
    code, so anything it writes unconditionally replaces the toolbar an
    admin built and the plugins other add-ons registered.
    """

    CUSTOM_TOOLBAR = 'undo redo | bold | DocentIMS_CreateAI_btn'

    def _site(self, other_settings='{}', toolbar=None, installed_before=False):
        from medialog.docenttheme import tinymce_setup
        registry = FakeRegistry(other_settings)
        registry.records['plone.toolbar'] = FakeRecord(
            toolbar or self.CUSTOM_TOOLBAR)
        registry.records['plone.menubar'] = FakeRecord('edit')
        registry.records['plone.plugins'] = FakeRecord(['code'])
        if installed_before:
            registry.records[tinymce_setup.BUILDER_BUNDLE_RECORD] = FakeRecord(
                '++plone++medialog.docenttheme/builder.js')
        return registry

    def _configure(self, registry):
        from medialog.docenttheme import tinymce_setup
        tinymce_setup.repair_registry_fields = lambda registry: None
        tinymce_setup.configure_tinymce(registry=registry)

    def setUp(self):
        from medialog.docenttheme import tinymce_setup
        self._repair = tinymce_setup.repair_registry_fields

    def tearDown(self):
        from medialog.docenttheme import tinymce_setup
        tinymce_setup.repair_registry_fields = self._repair

    def test_a_new_site_gets_the_standard_toolbar(self):
        from medialog.docenttheme.tinymce_setup import TOOLBAR
        registry = self._site()
        self._configure(registry)
        self.assertEqual(registry['plone.toolbar'], TOOLBAR)

    def test_a_reinstall_keeps_the_toolbar_menubar_and_plugins(self):
        registry = self._site()
        self._configure(registry)          # first install: the preset
        registry['plone.toolbar'] = self.CUSTOM_TOOLBAR   # admin drags
        registry['plone.menubar'] = 'edit view'
        registry['plone.plugins'] = ['code', 'accordion']
        self._configure(registry)          # reinstall
        self.assertEqual(registry['plone.toolbar'], self.CUSTOM_TOOLBAR)
        self.assertEqual(registry['plone.menubar'], 'edit view')
        self.assertEqual(registry['plone.plugins'], ['code', 'accordion'])

    def test_a_site_installed_before_this_change_keeps_its_toolbar(self):
        # No flag on it yet - it is recognised by the builder bundle the
        # theme registered when it was first installed.
        registry = self._site(installed_before=True)
        self._configure(registry)
        self.assertEqual(registry['plone.toolbar'], self.CUSTOM_TOOLBAR)

    def test_other_add_ons_plugins_survive_the_install(self):
        registry = self._site(json.dumps({
            'external_plugins': {
                'DocentIMS_CreateAI':
                    '/++plone++DocentIMS.ActionItems/tiny_mce/plugins/index.js',
            },
            'browser_spellcheck': True,
        }))
        self._configure(registry)
        data = json.loads(registry['plone.other_settings'])
        self.assertTrue(data['browser_spellcheck'])
        self.assertEqual(
            data['external_plugins']['DocentIMS_CreateAI'],
            '/++plone++DocentIMS.ActionItems/tiny_mce/plugins/index.js')
        self.assertEqual(data['external_plugins']['DocentIMS_Mentions'],
                         MENTIONS_URL)
        self.assertEqual(data['external_plugins']['docentextras'], EXTRAS_URL)

    def test_print_save_stays_with_the_add_on_that_already_provides_it(self):
        theirs = '/++plone++DocentIMS.TinyMCEModifications/tiny-extras.js'
        registry = self._site(json.dumps(
            {'external_plugins': {'docentextras': theirs}}))
        self._configure(registry)
        self.assertEqual(registry.plugins()['docentextras'], theirs)

    def test_other_settings_that_is_not_json_is_replaced_not_fatal(self):
        registry = self._site('not json at all')
        self._configure(registry)
        self.assertEqual(registry.plugins(), {
            'DocentIMS_Mentions': MENTIONS_URL, 'docentextras': EXTRAS_URL})


class TestCssVersionParameter(unittest.TestCase):
    """The theme parameter that puts a token in the stylesheet URL."""

    def _registry(self, params):
        reg = FakeRegistry()
        reg.records['plone.app.theming.interfaces.IThemeSettings'
                    '.parameterExpressions'] = FakeRecord(params)
        return reg

    def _params(self, reg):
        return reg.records['plone.app.theming.interfaces.IThemeSettings'
                           '.parameterExpressions'].value

    def test_adds_the_parameter(self):
        from medialog.docenttheme.upgrades import add_css_version_parameter
        reg = self._registry({'portal_url': 'python: portal.absolute_url()'})
        add_css_version_parameter(reg)
        self.assertIn('css_version', self._params(reg))

    def test_keeps_the_parameters_a_site_already_has(self):
        # A registry reimport cost a tenant its settings earlier this month.
        # This merges; it does not replace.
        from medialog.docenttheme.upgrades import add_css_version_parameter
        reg = self._registry({'portal_url': 'python: portal.absolute_url()',
                              'something_a_site_added': 'python: 1'})
        add_css_version_parameter(reg)
        params = self._params(reg)
        self.assertEqual(params['portal_url'],
                         'python: portal.absolute_url()')
        self.assertEqual(params['something_a_site_added'], 'python: 1')

    def test_running_it_twice_changes_nothing(self):
        from medialog.docenttheme.upgrades import add_css_version_parameter
        reg = self._registry({})
        add_css_version_parameter(reg)
        once = dict(self._params(reg))
        add_css_version_parameter(reg)
        self.assertEqual(self._params(reg), once)

    def test_a_site_without_the_record_is_left_alone(self):
        from medialog.docenttheme.upgrades import add_css_version_parameter
        reg = FakeRegistry()
        add_css_version_parameter(reg)   # must not raise
        self.assertEqual(reg.records, {})

    def test_the_token_changes_when_a_stylesheet_changes(self):
        # The whole point: same file, same token; touched file, new token.
        import os
        import time
        from medialog.docenttheme.browser.css_version import (
            THEME_STYLES, CssVersion)
        view = CssVersion(None, None)
        before = view()
        target = os.path.join(THEME_STYLES, 'add_form.css')
        os.utime(target, (time.time() + 5, time.time() + 5))
        try:
            self.assertNotEqual(view(), before)
        finally:
            os.utime(target, None)
