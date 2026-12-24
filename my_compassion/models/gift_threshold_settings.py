from odoo import models


class GiftThresholdSettings(models.Model):
    _inherit = "gift.threshold.settings"

    def _my2_gift_name(self):
        """The gift's MyCompassion name, which is translated, else the name of
        its gift type, which is not."""
        self.ensure_one()
        gift_type = self.gift_type_id
        return gift_type.product_id.my_compassion_name or gift_type.name

    def _my2_unique_names(self):
        """These rules without those whose gift name is already listed: the
        Nordic birthday gift has two gift types."""
        names = set()
        return self.filtered(
            lambda rule: (name := rule._my2_gift_name()) not in names
            and not names.add(name)
        )
