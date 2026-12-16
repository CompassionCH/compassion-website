from odoo import _, api, fields, models
from odoo.exceptions import UserError


class UtmCampaign(models.Model):
    _inherit = "utm.campaign"

    is_together_campaign = fields.Boolean(compute="_compute_is_together_campaign")

    def _get_together_projects(self):
        return (
            self.env["crowdfunding.project"]
            .sudo()
            .with_context(active_test=False)
            .search([("campaign_id", "in", self.ids)])
        )

    def _compute_is_together_campaign(self):
        campaigns = self._get_together_projects().campaign_id
        for campaign in self:
            campaign.is_together_campaign = campaign in campaigns

    @api.ondelete(at_uninstall=False)
    def _unlink_except_together_project(self):
        # The project is an _inherits child: deleting the campaign deletes it (T3770)
        projects = self._get_together_projects()
        if projects:
            raise UserError(
                _(
                    "These campaigns belong to Together projects and cannot be "
                    "deleted: %s",
                    ", ".join(projects.mapped("name")),
                )
            )
