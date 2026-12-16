from openupgradelib import openupgrade


@openupgrade.migrate()
def migrate(env, version):
    # T3687: the Muskathlon websites held copies of the registration form,
    # saved by accident from the website editor (they only added password
    # manager markup). A website copy hides every change of the module's form,
    # so those websites would never get the new layout and agreement ticks.
    copies = (
        env["ir.ui.view"]
        .with_context(active_test=False)
        .search(
            [
                ("key", "=", "website_event_compassion.event_registration_form"),
                ("website_id", "!=", False),
            ]
        )
    )
    # Website copies of views extending the form (Muskathlon fields) were
    # saved with it and point to these copies: remove them first. The views of
    # the modules then apply again on those websites.
    env["ir.ui.view"].with_context(active_test=False).search(
        [("inherit_id", "in", copies.ids), ("website_id", "!=", False)]
    ).unlink()
    copies.unlink()
