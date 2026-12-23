# The event of a crowdfunding project and its origins take the campaign of
# the project. The campaign the crm_compassion migration created for the
# event (peer-to-peer) is merged into the one of the project, so its origins,
# sponsorships and invoices follow. The sources of the participants are in
# the category Fundraiser.
from openupgradelib import openupgrade, openupgrade_merge_records

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    # Event campaigns used by no project, to merge into the project campaign
    cr.execute(
        """
        SELECT e.campaign_id, p.campaign_id
        FROM crowdfunding_project p
        JOIN crm_event_compassion e ON e.id = p.event_id
        WHERE e.campaign_id IS NOT NULL
            AND e.campaign_id <> p.campaign_id
            AND NOT EXISTS (
                SELECT 1 FROM crowdfunding_project o
                WHERE o.campaign_id = e.campaign_id
            )
        """
    )
    for old_campaign, project_campaign in cr.fetchall():
        openupgrade_merge_records.merge_records(
            env, "utm.campaign", [old_campaign], project_campaign, method="sql"
        )
    openupgrade.logged_query(
        cr,
        """
        UPDATE crm_event_compassion e
        SET campaign_id = p.campaign_id
        FROM crowdfunding_project p
        WHERE p.event_id = e.id AND e.campaign_id IS DISTINCT FROM p.campaign_id
        """,
    )
    openupgrade.logged_query(
        cr,
        """
        UPDATE recurring_contract_origin o
        SET campaign_id = p.campaign_id
        FROM crowdfunding_project p
        WHERE p.event_id = o.event_id AND o.campaign_id IS DISTINCT FROM p.campaign_id
        """,
    )
    openupgrade.logged_query(
        cr,
        """
        UPDATE recurring_contract c
        SET campaign_id = o.campaign_id
        FROM recurring_contract_origin o
        WHERE o.id = c.origin_id
            AND o.campaign_id IS NOT NULL
            AND c.campaign_id IS NULL
        """,
    )
    openupgrade.logged_query(
        cr,
        """
        UPDATE utm_source s
        SET category = 'fundraiser'
        FROM crowdfunding_participant p
        WHERE p.source_id = s.id AND s.category IS NULL
        """,
    )
