##############################################################################
#
#    Copyright (C) 2023 Compassion CH (http://www.compassion.ch)
#    @author: Zivi Service <zivi3@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################

# -*- coding: utf-8 -*-
from odoo import _, http
from odoo.http import request

from odoo.addons.auth_signup.controllers.main import AuthSignupHome

from .website_utils import resolve_host_my2_website


class SignupOverride(AuthSignupHome):
    @http.route("/web/signup", type="http", auth="public", website=True, sitemap=False)
    def web_auth_signup(self, *args, **kw):
        """
        Overrides the original signup page controller.
        Redirects logged-in users.
        """

        if request.session.uid and resolve_host_my2_website():
            return request.redirect(kw.get("redirect") or "/my2/dashboard/")

        # Without a signup token, only the email-verified (passwordless) signup
        # is allowed: a chosen password would skip the check of the email owner.
        if not kw.get("token"):
            for field in ("password", "confirm_password"):
                request.params.pop(field, None)
                kw.pop(field, None)
            # The passwordless signup creates the account from these values and,
            # unlike Odoo's own one, does not add the language of the page.
            request.params["lang"] = request.env.lang

        response = super().web_auth_signup(*args, **kw)
        qcontext = getattr(response, "qcontext", None)
        if not qcontext or kw.get("token"):
            return response
        # Our own texts: the OCA passwordless signup has no sv/de/it ones, and
        # must not tell whether an email already has an account (T2145).
        login = qcontext.get("login")
        check_email = _("Check your email to activate your account!")
        if (
            qcontext.get("error")
            and request.httprequest.method == "POST"  # OCA also signs up on GET
            and login
            and request.env["res.users"].sudo().search_count([("login", "=", login)])
        ):
            # Answer as for a new account and mail the owner a reset link
            request.env["res.users"].sudo().reset_password(login)
            del qcontext["error"]
            qcontext["message"] = check_email
            response.template = "auth_signup.reset_password"
        elif qcontext.get("error"):
            qcontext["error"] = _(
                "We couldn't create an account with the details you entered. "
                "Please contact us if you need help."
            )
        elif qcontext.get("message"):
            qcontext["message"] = check_email
        return response
