# Class to add a registration edit form in MyCompassion
from odoo import api, fields, models


class RegistrationForm(models.TransientModel):
    _name = "event.registration.form"
    _description = "Event Registration Form (Edit)"

    registration_id = fields.Many2one("event.registration", required=True)
    profile_picture = fields.Image(
        related="registration_id.profile_picture", readonly=False
    )
    profile_name = fields.Char(related="registration_id.profile_name", readonly=False)
    ambassador_quote = fields.Text(
        related="registration_id.ambassador_quote", readonly=False
    )
    receive_ambassador_receipts = fields.Boolean(
        related="registration_id.partner_id.receive_ambassador_receipts",
        readonly=False,
    )
    passport = fields.Binary(string="Passport")
    criminal_record = fields.Binary(string="Criminal Record")
    comments = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        """The forms of the participant (profile, passport, criminal record) all
        create this record. A browser doesn't send an unticked box: the receipts
        are refused when they are missing from the profile form, the only one
        with a profile name, and left as they are by the other forms."""
        for vals in vals_list:
            if "profile_name" in vals:
                vals.setdefault("receive_ambassador_receipts", False)
        forms = super().create(vals_list)
        for form in forms:
            docs_to_save = {}
            if form.passport:
                docs_to_save["passport"] = form.passport
            if form.criminal_record:
                docs_to_save["criminal_record"] = form.criminal_record
            if docs_to_save:
                form.registration_id.sudo().write(docs_to_save)

            if form.comments:
                form.registration_id.sudo().message_post(
                    body=form.comments,
                    author_id=form.registration_id.partner_id.id,
                    subtype_xmlid="mail.mt_comment",
                )
        return forms
