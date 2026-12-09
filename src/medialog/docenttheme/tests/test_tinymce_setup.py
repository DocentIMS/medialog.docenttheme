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


class TestDocentLookInTheEditor(unittest.TestCase):
    """The editor's pickers and Styles pulldown carry the Docent theme."""

    def _site(self, other_settings='{}'):
        registry = FakeRegistry(other_settings)
        registry.records['plone.formats'] = FakeRecord(
            json.dumps({'discreet': {'inline': 'span', 'classes': 'discreet'}}))
        registry.records['plone.inline_styles'] = FakeRecord(
            ['Bold|bold|bold'])
        registry.records['plone.block_styles'] = FakeRecord(['Paragraph|p'])
        return registry

    def _settings(self, registry):
        return json.loads(registry['plone.other_settings'])

    def _apply(self, registry):
        from medialog.docenttheme.tinymce_setup import apply_docent_look
        apply_docent_look(registry)

    def test_every_picker_colour_is_a_colour_of_the_theme(self):
        import os
        import re
        from medialog.docenttheme import tinymce_setup
        css = os.path.join(os.path.dirname(tinymce_setup.__file__),
                           'theme', 'styles', 'theme.css')
        with open(css, encoding='utf-8') as f:
            root = f.read()
        tokens = {m.lower() for m in re.findall(
            r'--docent-[a-z-]+:\s*#([0-9a-fA-F]{6})\b', root)}
        for value, name in tinymce_setup.DOCENT_COLORS:
            self.assertIn(value.lower(), tokens,
                          '%s (%s) is not a --docent-* colour' % (name, value))

    def test_the_colour_picker_gets_the_docent_colours(self):
        registry = self._site()
        self._apply(registry)
        colour_map = self._settings(registry)['color_map']
        self.assertEqual(colour_map[:4],
                         ['64041F', 'Docent maroon', '1F5F6E', 'Docent teal'])
        self.assertEqual(len(colour_map) % 2, 0)

    def test_the_font_list_is_inter_and_nothing_else(self):
        registry = self._site()
        self._apply(registry)
        fonts = self._settings(registry)['font_family_formats']
        self.assertTrue(fonts.startswith('Inter=Inter,'))
        self.assertNotIn(';', fonts)

    def test_raw_class_names_are_no_longer_imported_into_styles(self):
        registry = self._site()
        self._apply(registry)
        self.assertNotIn('tinymce-formats.css',
                         self._settings(registry)['importcss_file_filter'])

    def test_named_styles_are_added_and_existing_ones_kept(self):
        registry = self._site()
        self._apply(registry)
        formats = json.loads(registry['plone.formats'])
        self.assertIn('discreet', formats)
        self.assertEqual(formats['docenthighlight']['classes'],
                         'highlight-inline')
        self.assertEqual(registry['plone.inline_styles'],
                         ['Bold|bold|bold', 'Highlight|docenthighlight'])
        self.assertEqual(registry['plone.block_styles'],
                         ['Paragraph|p', 'Callout box|docentcallout'])

    def test_a_sites_own_colours_and_plugins_are_kept(self):
        registry = self._site(json.dumps({
            'color_map': ['000000', 'Black'],
            'external_plugins': {'x': '/x.js'},
        }))
        self._apply(registry)
        settings = self._settings(registry)
        self.assertEqual(settings['color_map'], ['000000', 'Black'])
        self.assertEqual(settings['external_plugins'], {'x': '/x.js'})
        self.assertIn('font_family_formats', settings)

    def test_running_it_twice_changes_nothing(self):
        registry = self._site()
        self._apply(registry)
        before = {k: r.value if not isinstance(r.value, list)
                  else list(r.value) for k, r in registry.records.items()}
        self._apply(registry)
        after = {k: r.value for k, r in registry.records.items()}
        self.assertEqual(before, after)

    def test_the_page_text_styles_reach_the_served_stylesheet(self):
        import os
        from medialog.docenttheme import tinymce_setup
        css = os.path.join(os.path.dirname(tinymce_setup.__file__),
                           'theme', 'styles', 'theme.min.css')
        with open(css, encoding='utf-8') as f:
            served = f.read()
        self.assertIn('.mce-content-body h1,#parent-fieldname-text h1'
                      '{font-size:26px}', served)
        self.assertIn('.mce-content-body table th', served)
        self.assertIn('#parent-fieldname-text h6{color:var(--docent-brand)',
                      served)


class TestColourAndFontButtons(unittest.TestCase):
    """Text colour and Font go on the toolbar; nothing else moves."""

    def _toolbar(self, value):
        from medialog.docenttheme.tinymce_setup import (
            add_colour_and_font_buttons)
        registry = FakeRegistry()
        registry.records['plone.toolbar'] = FakeRecord(value)
        add_colour_and_font_buttons(registry)
        add_colour_and_font_buttons(registry)
        return registry['plone.toolbar']

    def test_the_standard_toolbar_has_both(self):
        from medialog.docenttheme.tinymce_setup import TOOLBAR
        self.assertIn('forecolor', TOOLBAR.split())
        self.assertIn('fontfamily', TOOLBAR.split())

    def test_added_next_to_italic_and_styles(self):
        self.assertEqual(
            self._toolbar('undo redo | styles | bold italic | bullist'),
            'undo redo | styles fontfamily | bold italic forecolor | bullist')

    def test_added_at_the_end_of_a_toolbar_without_those(self):
        self.assertEqual(self._toolbar('undo redo'),
                         'undo redo | forecolor | fontfamily')

    def test_a_toolbar_that_has_them_is_left_alone(self):
        toolbar = 'fontfamily forecolor | undo'
        self.assertEqual(self._toolbar(toolbar), toolbar)

    def test_font_goes_after_the_styles_pulldown_under_its_old_name(self):
        self.assertEqual(self._toolbar('styleselect | bold italic'),
                         'styleselect fontfamily | bold italic forecolor')


class TestHeadingNamesAndNoCustomColour(unittest.TestCase):

    def _site(self, headers, other_settings='{}'):
        registry = FakeRegistry(other_settings)
        registry.records['plone.header_styles'] = FakeRecord(headers)
        return registry

    def _apply(self, registry):
        from medialog.docenttheme.tinymce_setup import apply_docent_look
        apply_docent_look(registry)
        apply_docent_look(registry)

    def test_header_becomes_heading(self):
        registry = self._site(['Header 1|h1', 'Header 6|h6'])
        self._apply(registry)
        self.assertEqual(registry['plone.header_styles'],
                         ['Heading 1|h1', 'Heading 6|h6'])

    def test_a_sites_own_title_is_kept(self):
        registry = self._site(['Big title|h1', 'Header 2|h2|icon'])
        self._apply(registry)
        self.assertEqual(registry['plone.header_styles'],
                         ['Big title|h1', 'Heading 2|h2|icon'])

    def test_the_picker_offers_no_custom_colour(self):
        registry = self._site(['Header 1|h1'])
        self._apply(registry)
        settings = json.loads(registry['plone.other_settings'])
        self.assertIs(settings['custom_colors'], False)

    def test_a_site_that_already_has_docent_colours_gets_it_too(self):
        registry = self._site(
            ['Header 1|h1'], json.dumps({'color_map': ['000000', 'Black']}))
        self._apply(registry)
        settings = json.loads(registry['plone.other_settings'])
        self.assertIs(settings['custom_colors'], False)
        self.assertEqual(settings['color_map'], ['000000', 'Black'])
