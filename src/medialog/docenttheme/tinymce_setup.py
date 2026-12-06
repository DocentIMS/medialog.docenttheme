# -*- coding: utf-8 -*-
"""Standardised TinyMCE configuration for DocentIMS sites.

Rebinds the managed TinyMCE registry fields to their current schema
definition (the ``menubar`` field type differs across Plone versions -
``schema.List`` on Plone 6.0 / plone.base 1.x, ``schema.TextLine`` on
Plone 6.1+ / plone.base 4.x - and vocabularies drift, e.g. plugins gaining
accordion), then applies a standard editor preset. ``apply_preset`` coerces
each value to the record's actual field type, so it stays valid regardless
of which schema is installed. Safe to run repeatedly.

The preset is written ONCE per site. The theme is the last add-on a build
activates, and it is also what runs again when somebody reinstalls it, so
an unconditional write here undid whatever the admin had built in the
drag-and-drop toolbar builder and whatever other add-ons had registered.
After the first install the toolbar, menubar and plugins are the site's
own, and Other Settings is only ever merged into - never replaced.

We deliberately rebind only the fields this preset writes, rather than
calling registry.registerInterface(ITinyMCESchema). A full-schema refresh
iterates every field in the schema and can trip on the persistent-field
adapter of an unrelated field; the targeted approach below avoids that.
"""
import json
import logging

from plone.base.interfaces import ITinyMCESchema
from plone.registry.interfaces import IPersistentField
from plone.registry.interfaces import IRegistry
from zope.component import getUtility

logger = logging.getLogger("medialog.docenttheme")

MENUBAR = ["edit", "table", "format", "tools", "view", "insert"]

TOOLBAR = (
    "ltr rtl | undo redo | styles | bold italic | "
    "alignleft aligncenter alignright alignjustify | "
    "bullist numlist outdent indent | accordion | inserttable | "
    "unlink plonelink ploneimage"
)

PLUGINS = [
    "accordion", "code", "fullscreen", "lists", "media", "nonbreaking",
    "pagebreak", "preview", "searchreplace", "table", "visualchars", "wordcount",
]

# URL of our extra-buttons plugin (Print + Plone-wired Save), served from the
# package's static directory and loaded via external_plugins.
EXTRAS_URL = "/++plone++medialog.docenttheme/tiny-extras.js"

# The @-mention dropdown, served from DocentIMS.ActionItems - which is
# where the endpoint that feeds it and the parser that reads its output
# both live. It used to point into a package that left the build in
# docent-server-build #232: every editor then asked for a
# plugin that was no longer installed, logged "Failed to load plugin:
# mentions_autocomplete", and typing @ offered nobody.
MENTIONS_URL = "/++plone++DocentIMS.ActionItems/tiny_mce/plugins/mentions.js"

# Set once the preset has been written, so it is never written again.
PRESET_APPLIED = "medialog.docenttheme.tinymce_preset_applied"

# The toolbar-builder bundle upgrades.register_builder_bundle registers on
# install. A site that has it had this theme installed before the flag
# above existed, so it counts as already set up.
BUILDER_BUNDLE_RECORD = "plone.bundles/docenttheme-tinymce-builder.jscompilation"

MANAGED_FIELDS = ("menubar", "toolbar", "plugins", "other_settings")


def add_extras_plugin(registry):
    """Merge the docentextras external plugin into the existing other_settings.

    Unlike apply_preset() this preserves the admin's toolbar/menu/plugins and
    any other other_settings keys - it only ensures the Print/Save plugin URL
    is registered. Used by the upgrade step so existing sites gain the buttons
    without losing their customisations.
    """
    rec = registry.records.get("plone.other_settings")
    if rec is None:
        return
    try:
        data = json.loads(rec.value or "{}")
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    ext = data.get("external_plugins") or {}
    ext["docentextras"] = EXTRAS_URL
    data["external_plugins"] = ext
    registry["plone.other_settings"] = json.dumps(data)
    logger.info("Registered docentextras (Print/Save) external plugin.")


def fix_mentions_plugin(registry):
    """Point the @-mention dropdown at the plugin that still exists.

    Existing sites carry the external_plugins map in their own registry,
    so changing MENTIONS_URL above only helps a fresh install. This
    rewrites what is already there: it drops the dead
    "mentions_autocomplete" entry, which pointed into a package that had
    left the build, and adds
    "DocentIMS_Mentions" pointing at DocentIMS.ActionItems - where the
    endpoint feeding the dropdown and the parser reading its output both
    live.

    Everything else in other_settings is left as the admin has it, the
    same way add_extras_plugin works.
    """
    rec = registry.records.get("plone.other_settings")
    if rec is None:
        return
    try:
        data = json.loads(rec.value or "{}")
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    ext = data.get("external_plugins") or {}
    removed = ext.pop("mentions_autocomplete", None)
    ext["DocentIMS_Mentions"] = MENTIONS_URL
    data["external_plugins"] = ext
    registry["plone.other_settings"] = json.dumps(data)
    logger.info(
        "@-mentions plugin now %s%s", MENTIONS_URL,
        " (replaced %s)" % removed if removed else "")


def repair_registry_fields(registry):
    """Rebind each managed field to its current (correct) schema definition."""
    for fname in MANAGED_FIELDS:
        rec_name = "plone." + fname
        if rec_name not in registry.records:
            continue
        # Best-effort: on newer plone.registry (>=3) this assignment can raise
        # "The record's field must be an IPersistentField." for some field types.
        # A field-repair failure must NOT abort the whole theme install
        # (DocentIMS.TinyMCEModifications performs this repair properly too).
        try:
            new_field = IPersistentField(ITinyMCESchema[fname])
            new_field.interfaceName = "plone.base.interfaces.ITinyMCESchema"
            new_field.fieldName = fname
            registry.records[rec_name].field = new_field
            logger.info("Repaired TinyMCE registry field %s.", rec_name)
        except Exception as e:
            logger.warning("Skipped TinyMCE field repair for %s: %s", rec_name, e)


def _coerce_to_field(record, value):
    """Coerce a preset value to the record field's actual type.

    The managed TinyMCE fields changed type across Plone versions - e.g.
    ``menubar`` is a ``schema.List`` on Plone 6.0 (plone.base 1.x) but a
    ``schema.TextLine`` on Plone 6.1+ (plone.base 4.x). Rather than assume a
    single schema, look at the record's field: if it is a collection, express
    the value as a list of space-separated tokens; otherwise as a plain
    string. This keeps the preset valid on both schemas.
    """
    field = getattr(record, "field", None)
    is_collection = field is not None and hasattr(field, "value_type")
    if is_collection:
        if isinstance(value, str):
            return value.split()
        return list(value)
    # Scalar (TextLine/Text) field.
    if isinstance(value, (list, tuple)):
        return " ".join(value)
    return value


def _write(registry, name, value):
    """Set a registry record, coercing to its field type. Never fatal.

    A single field's type mismatch must not abort the whole theme install
    (the authoritative repair lives in DocentIMS.TinyMCEModifications).
    """
    record = registry.records.get(name)
    if record is None:
        return
    try:
        registry[name] = _coerce_to_field(record, value)
    except Exception as e:
        logger.warning("Skipped TinyMCE preset write for %s: %s", name, e)


def apply_preset(registry):
    """Write the standard toolbar, menubar and plugins.

    Other Settings is not part of it: see merge_external_plugins.
    """
    _write(registry, "plone.menubar", MENUBAR)
    _write(registry, "plone.toolbar", TOOLBAR)
    _write(registry, "plone.plugins", list(PLUGINS))
    logger.info("TinyMCE standardised preset applied.")


def merge_external_plugins(registry):
    """Add this theme's external plugins to Other Settings, keeping the rest.

    Other add-ons register their plugins in the same map (the Tasks add-on
    its Create AI button, DocentIMS.TinyMCEModifications its own Print/Save
    script) and they are activated before the theme, so replacing the record
    dropped theirs. This only adds:

    * the @-mention plugin, always at the URL that exists;
    * Print/Save, unless something already provides ``docentextras`` -
      DocentIMS.TinyMCEModifications ships the newer copy of that script
      and must not be pointed back at this one.
    """
    rec = registry.records.get("plone.other_settings")
    if rec is None:
        return
    try:
        data = json.loads(rec.value or "{}")
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    ext = data.get("external_plugins")
    if not isinstance(ext, dict):
        ext = {}
    ext["DocentIMS_Mentions"] = MENTIONS_URL
    ext.setdefault("docentextras", EXTRAS_URL)
    data["external_plugins"] = ext
    new_value = json.dumps(data)
    if new_value != rec.value:
        registry["plone.other_settings"] = new_value
        logger.info("Merged the theme's external plugins into Other Settings.")


def preset_already_applied(registry):
    """Has this site had its editor set up by the theme before?"""
    return (PRESET_APPLIED in registry.records
            or BUILDER_BUNDLE_RECORD in registry.records)


def mark_preset_applied(registry):
    """Remember that the preset was written, so a reinstall leaves it be."""
    if PRESET_APPLIED in registry.records:
        return
    try:
        from plone.registry import field
        from plone.registry import Record
        registry.records[PRESET_APPLIED] = Record(
            field.Bool(title=u"Docent theme: editor preset applied"), True)
    except Exception as e:
        logger.warning("Could not record that the preset was applied: %s", e)


def configure_tinymce(context=None, registry=None):
    """Repair drift, apply the preset the first time only, merge plugins.

    Idempotent. On a site the theme has already set up, the toolbar,
    menubar and plugins are left exactly as the admin has them.
    """
    if registry is None:
        registry = getUtility(IRegistry)
    repair_registry_fields(registry)
    if preset_already_applied(registry):
        logger.info("TinyMCE preset already applied once; "
                    "toolbar, menubar and plugins left as they are.")
    else:
        apply_preset(registry)
    mark_preset_applied(registry)
    merge_external_plugins(registry)
