from openupgradelib import openupgrade


@openupgrade.migrate()
def migrate(env, version):
    # T3687: the Muskathlon page view was flagged "no update" in the database,
    # so it kept a 2024 version that shows an empty "Sports" title on every
    # event page, also trips without sport disciplines. Lifting the flag before
    # the data loads makes the upgrade reload the view from the module.
    env.cr.execute(
        """
        UPDATE ir_model_data SET noupdate = FALSE
        WHERE module = 'muskathlon' AND name = 'muskathlon_details'
          AND model = 'ir.ui.view'
        """
    )
