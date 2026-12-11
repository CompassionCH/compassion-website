from odoo import fields, models


class CorrespondenceCraft(models.Model):
    _name = "correspondence.craft"
    _description = "Letter craft or colouring sheet"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    website_published = fields.Boolean()
    image = fields.Image(
        required=True,
        max_width=2480,
        max_height=3508,
        help="Printed as a full A4 page after the letter. Use a portrait image of"
        " at least 1240 px wide.",
    )
