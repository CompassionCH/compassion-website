##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import re
from importlib import util
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from lxml import html

from odoo.tests import HttpCase, tagged
from odoo.tools.translate import TranslationImporter

from odoo.addons.my_compassion.tools.translations import reapply_translations

BOUND_KEYS = [
    "my_compassion.my2_login_template",
    "my_compassion.my2_login_form",
    "my_compassion.my2_signup_fields",
    "my_compassion.my2_signup_form",
    "my_compassion.my2_reset_password_form",
    "my_compassion.my2_change_password_fullpage",
    "my_compassion.my2_contactus_page",
    "my_compassion.child_protection_charter_page_override",
    "my_compassion.child_protection_charter_confirmation_page_override",
]


@tagged("post_install", "-at_install")
class TestMy2WebsiteViews(HttpCase):
    """A second MyCompassion website (e.g. Poland) gets the login, signup
    and consent views bound to the first one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.my2_website = cls.env.ref("my_compassion.my2_website")
        # The only language of the test websites: a page is not redirected to
        # the address of another one.
        english = cls.env.ref("base.lang_en")
        cls.english_only = {
            "default_lang_id": english.id,
            "language_ids": [(6, 0, english.ids)],
        }
        cls.website = cls.env["website"].create(
            {
                **cls.english_only,
                "name": "Second MyCompassion",
                "domain": cls.base_url(),
                "is_my_compassion": True,
                "auth_signup_uninvited": "b2c",
            }
        )
        # The first website shares the test domain otherwise.
        cls.my2_website.domain = "http://my2.example.com"
        # The destination parent must exist when the theme hook copies its views.
        parent = cls.env.ref("auth_signup.fields")
        cls.signup_fields_parent = parent.copy(
            {"key": parent.key, "website_id": cls.website.id}
        )
        theme = cls.env.ref("base.module_theme_compassion_2025")
        for website in (cls.my2_website | cls.website).filtered(
            lambda website: website.theme_id != theme
        ):
            website.theme_id = theme
            theme.with_context(apply_new_theme=True)._theme_load(website)

    def _copies(self, website=None):
        website = website or self.website
        return (
            self.env["ir.ui.view"]
            .with_context(active_test=False)
            .search([("key", "in", BOUND_KEYS), ("website_id", "=", website.id)])
        )

    def _website_page(self, website, path):
        response = self.url_open(path, allow_redirects=False)
        self.assertEqual(response.status_code, 200)
        # The branded layout can emit a stylesheet before the HTML element.
        website_ids = re.findall(
            r'<html\b[^>]*\bdata-website-id="([^"]+)"', response.text
        )
        self.assertEqual(website_ids, [str(website.id)])
        return html.fromstring(response.content)

    def _assert_branded_signup(self, website):
        page = self._website_page(website, "/web/signup")
        self.assertTrue(page.find_class("my2-signup-form"))
        consent = page.xpath('//input[@name="privacy_policy"]')
        self.assertEqual(len(consent), 1)
        self.assertEqual(consent[0].get("type"), "checkbox")
        self.assertIn("required", consent[0].attrib)

    def test_bound_views_copied(self):
        copies = self._copies()
        self.assertEqual(set(copies.mapped("key")), set(BOUND_KEYS))
        for copy in copies:
            original = self.env.ref(copy.key)
            self.assertEqual(copy.inherit_id.key, original.inherit_id.key)
            self.assertEqual(copy.arch, original.arch)
            # Not the module's record: a copy the update refreshes.
            self.assertNotEqual(copy.xml_id, copy.key)
        signup_fields = copies.filtered_domain(
            [("key", "=", "my_compassion.my2_signup_fields")]
        )
        self.assertEqual(signup_fields.inherit_id.id, self.signup_fields_parent.id)

    def test_copied_once(self):
        self.website._configure_my_compassion_portal()
        self.assertEqual(len(self._copies()), len(BOUND_KEYS))

    def test_archived_copy_stays_archived(self):
        copy = self._copies().filtered(
            lambda v: v.key == "my_compassion.my2_contactus_page"
        )
        copy.active = False
        self.website._copy_my2_website_views()
        self.assertFalse(copy.active)
        self.assertEqual(len(self._copies()), len(BOUND_KEYS))

    def _polish_catalog(self, translation):
        """The catalog of the module with one translation of the Name label."""
        catalog = BytesIO(
            (
                'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n\n'
                "#. module: my_compassion\n"
                "#: model_terms:ir.ui.view,arch_db:my_compassion.my2_signup_fields\n"
                f'msgid "Given name"\nmsgstr "{translation}"\n'
            ).encode()
        )
        catalog.name = "pl_PL.po"
        return catalog

    def _update_with_a_new_label(self):
        """What a module update does before it loads the catalogs: the new text
        of the view reaches the copies, in English."""
        self.env["res.lang"]._activate_lang("pl_PL")
        view = self.env.ref("my_compassion.my2_signup_fields")
        copy = self._copies().filtered(lambda v: v.key == view.key)
        arch = view.with_context(lang=None).arch_db
        self.assertIn(">Name<", arch)
        view.with_context(
            install_filename="my_compassion/templates/pages/my2_login_template.xml"
        )._load_records_write({"arch": arch.replace(">Name<", ">Given name<")})
        self.assertIn("Given name", copy.with_context(lang="pl_PL").arch_db)
        return view, copy

    def _load_catalog(self, translation, overwrite=False):
        importer = TranslationImporter(self.env.cr, verbose=False)
        importer.load(self._polish_catalog(translation), "po", "pl_PL")
        importer.save(overwrite=overwrite)
        self.env.invalidate_all()

    def _finish_loading(self, overwrite=False):
        """The step of Odoo that follows the import of the catalogs."""
        with patch.object(TranslationImporter, "load_file"):
            self.env["ir.module.module"]._load_module_terms(
                ["my_compassion"], {"pl_PL"}, overwrite=overwrite
            )
        self.env.invalidate_all()

    def test_copy_gets_the_translations_of_a_later_version(self):
        _view, copy = self._update_with_a_new_label()
        self._load_catalog("Imię")
        self._finish_loading()
        self.assertIn("Imię", copy.with_context(lang="pl_PL").arch_db)
        self.assertNotIn("Given name", copy.with_context(lang="pl_PL").arch_db)
        self.assertIn("Given name", copy.with_context(lang="en_US").arch_db)
        self.assertFalse(copy.arch_updated)

    def test_translation_edited_on_the_website_is_kept(self):
        _view, copy = self._update_with_a_new_label()
        copy.update_field_translations(
            "arch_db", {"pl_PL": {"Given name": "Twoje imię"}}
        )
        self._load_catalog("Imię")
        self._finish_loading()
        self.assertIn("Twoje imię", copy.with_context(lang="pl_PL").arch_db)
        self._finish_loading(overwrite=True)
        self.assertNotIn("Twoje imię", copy.with_context(lang="pl_PL").arch_db)

    def test_overwrite_takes_a_translation_spelled_as_in_english(self):
        """As the German translation of Name, which is Name."""
        _view, copy = self._update_with_a_new_label()
        self._load_catalog("Given name")
        copy.update_field_translations(
            "arch_db", {"pl_PL": {"Given name": "Twoje imię"}}
        )
        self._finish_loading()
        self.assertIn("Twoje imię", copy.with_context(lang="pl_PL").arch_db)
        self._finish_loading(overwrite=True)
        self.assertNotIn("Twoje imię", copy.with_context(lang="pl_PL").arch_db)

    def test_corrected_translation_reaches_the_copy(self):
        view, copy = self._update_with_a_new_label()
        for record in view | copy:
            record.update_field_translations(
                "arch_db", {"pl_PL": {"Given name": "Nazwa"}}
            )
        copy.update_field_translations(
            "arch_db", {"pl_PL": {"Confirm Password": "Moje powtórz"}}
        )
        reference = "model_terms:ir.ui.view,arch_db:my_compassion.my2_signup_fields"

        def load_file(importer, _path, lang):
            importer.load(self._polish_catalog("Imię"), "po", lang)

        with patch.object(TranslationImporter, "load_file", load_file):
            reapply_translations(
                self.env, "my_compassion", {"pl_PL": [[reference, "Given name"]]}
            )
        self.env.invalidate_all()
        for record in view | copy:
            self.assertIn("Imię", record.with_context(lang="pl_PL").arch_db)
        self.assertIn("Moje powtórz", copy.with_context(lang="pl_PL").arch_db)

    def test_bound_view_copy_keeps_polish_translation(self):
        source = self.env.ref("my_compassion.my2_signup_fields")
        self._copies().filtered_domain([("key", "=", source.key)]).unlink()
        self.env["res.lang"]._activate_lang("pl_PL")
        source.update_field_translations("arch_db", {"pl_PL": {"Name": "Nazwa"}})

        self.website._copy_my2_website_views()

        copied = self._copies().filtered_domain([("key", "=", source.key)])
        self.assertIn(
            '<t t-set="label">Nazwa</t>', copied.with_context(lang="pl_PL").arch
        )

    def test_migration_preserves_active_desktop_header(self):
        header = self.env.ref("website_sale.template_header_default")
        header.with_context(website_id=self.my2_website.id).write({"active": True})
        header_copy = self.env["ir.ui.view"].search(
            [("key", "=", header.key), ("website_id", "=", self.my2_website.id)]
        )
        self.assertTrue(header_copy.active)

        migration_path = (
            Path(__file__).parents[1]
            / "migrations"
            / "0.0.0"
            / "end-my2-website-views.py"
        )
        spec = util.spec_from_file_location("my_compassion_migration", migration_path)
        migration = util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.migrate(self.env.cr, "18.0.1.0.36")

        self.assertTrue(header_copy.active)

    def test_primary_bound_view_copy_has_no_parent(self):
        views = self.env["ir.ui.view"]
        views.create(
            {
                "name": "Unrelated partner form",
                "type": "form",
                "model": "res.partner",
                "arch": "<form/>",
                "website_id": self.website.id,
            }
        )
        key = "my_compassion.test_primary_bound_view"
        source = views.create(
            {
                "name": "Standalone portal template",
                "type": "qweb",
                "key": key,
                "arch": f'<t t-name="{key}"><div/></t>',
                "website_id": self.my2_website.id,
            }
        )
        self.env["ir.model.data"].create(
            {
                "module": "my_compassion",
                "name": "test_primary_bound_view",
                "model": source._name,
                "res_id": source.id,
            }
        )

        self.website.write({"is_my_compassion": True})

        copied = views.search([("key", "=", key), ("website_id", "=", self.website.id)])
        self.assertTrue(copied)
        self.assertFalse(copied.inherit_id)

    def test_signup_asks_the_consent(self):
        self._assert_branded_signup(self.website)

    def _create_unthemed_portal(self):
        self.website.domain = "http://themed-portal.example.com"
        self.website.flush_recordset(["domain"])
        return self.env["website"].create(
            {
                **self.english_only,
                "name": "Unthemed MyCompassion",
                "domain": self.base_url(),
                "is_my_compassion": True,
                "auth_signup_uninvited": "b2c",
            }
        )

    def test_choosing_theme_after_flagging_enables_branded_signup(self):
        website = self._create_unthemed_portal()
        self.assertFalse(website.theme_id)
        theme = self.my2_website.theme_id.with_context(website_id=website.id)

        # Use the installed theme templates in the test transaction.
        with patch.object(
            type(theme),
            "_theme_upgrade_upstream",
            autospec=True,
            side_effect=lambda module: module._theme_load(website),
        ):
            theme.button_choose_theme()

        self._assert_branded_signup(website)

    def test_shared_unrelated_theme_does_not_get_portal_copies(self):
        theme = self.env.ref("base.module_theme_default")
        self.my2_website.theme_id = theme
        website = self.env["website"].create(
            {
                "name": "Default-theme MyCompassion",
                "is_my_compassion": True,
                "theme_id": theme.id,
            }
        )
        self.assertFalse(self._copies(website))

    def test_unthemed_website_keeps_signup_and_login(self):
        website = self._create_unthemed_portal()
        self.assertFalse(website.theme_id)
        for path in ("/web/signup", "/web/login"):
            with self.subTest(path=path):
                self._website_page(website, path)

        self.assertFalse(self._copies(website))
