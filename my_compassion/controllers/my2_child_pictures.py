##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64
import io
import re
import zipfile

import babel.dates
from dateutil.relativedelta import relativedelta
from werkzeug.exceptions import NotFound

from odoo import _, http
from odoo.http import content_disposition, request
from odoo.tools import format_date
from odoo.tools.mimetypes import guess_mimetype

from .website_utils import safe_int

# Pictures shown at first, and added by each "Show more pictures".
PICTURES_PER_PAGE = 12
THUMBNAIL_URL = "/web/image/compassion.child.pictures/{id}/fullshot/400x533"
PICTURE_URL = "/web/image/compassion.child.pictures/{id}/fullshot"
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif"}


def _sponsored_children(partner):
    """The children whose pictures the partner may see: the children of the
    Letters page, sorted by first name."""
    sponsorships = _visible_sponsorships(partner)
    return sponsorships.child_id.sorted(lambda c: (c.preferred_name or "").lower())


def _visible_sponsorships(partner):
    return partner.sponsorship_ids.filtered(
        lambda s: s.can_show_on_my_compassion and s.state != "draft"
    )


def _file_name(child, picture, used):
    """A readable file name like Amina_2025-09-14.jpg, unique within used."""
    name = re.sub(r"[^\w-]+", "_", child.preferred_name or "picture").strip("_")
    stem = f"{name}_{picture.date or picture.id}"
    raw = base64.b64decode(picture.fullshot)
    extension = EXTENSIONS.get(guess_mimetype(raw), "jpg")
    file_name = f"{stem}.{extension}"
    count = 1
    while file_name in used:
        count += 1
        file_name = f"{stem}_{count}.{extension}"
    used.add(file_name)
    return file_name, raw


class MyCompassionChildPicturesController(http.Controller):
    def _get_child(self, partner, child_id):
        """The requested child, if the partner sponsors it, else the first
        sponsored child (no child_id) or an empty record (someone else's)."""
        children = _sponsored_children(partner)
        if child_id is None:
            return children[:1], children
        return children.filtered(lambda c: c.id == child_id), children

    def _is_sponsor_themselves(self):
        """False when a staff member is logged in as the sponsor
        (impersonate_login): their visit must not hide the new pictures."""
        return not request.session.get("impersonate_from_uid")

    def _picture_label(self, child, picture):
        """Month and year of the picture, and the child's age at that date."""
        label = {"date": "", "age": ""}
        if picture.date:
            label["date"] = babel.dates.format_date(
                picture.date, format="LLLL y", locale=request.env.lang or "en_US"
            ).capitalize()
            if child.birthdate and child.birthdate <= picture.date:
                years = relativedelta(picture.date, child.birthdate).years
                label["age"] = _("%(years)s years old", years=years)
        return label

    @http.route(
        "/my2/children/pictures",
        type="http",
        auth="user",
        website=True,
        sitemap=False,
    )
    def my2_render_child_pictures_page(self, **kwargs):
        partner = request.env.user.partner_id
        child, children = self._get_child(
            partner, safe_int(kwargs.get("child_id"), None)
        )
        if not child:
            return request.redirect("/my2/children")

        pictures = child._my2_visible_pictures()
        sponsorship = child.my_sponsorship_id
        visit_model = request.env["my2.child.picture.visit"].sudo()
        # Read the "new" limit before this visit moves it.
        child_sponsorships = _visible_sponsorships(partner).filtered(
            lambda s: s.child_id == child
        )
        new_since = visit_model._get_new_since(partner, child_sponsorships).get(
            child.id
        )
        if self._is_sponsor_themselves():
            visit_model._mark_visited(partner, child)

        items = []
        for picture in pictures:
            items.append(
                {
                    "id": picture.id,
                    "thumbnail_url": THUMBNAIL_URL.format(id=picture.id),
                    "url": PICTURE_URL.format(id=picture.id),
                    "download_url": (
                        f"/my2/children/pictures/download?child_id={child.id}"
                        f"&picture_id={picture.id}"
                    ),
                    "is_new": bool(new_since and picture.create_date > new_since),
                    **self._picture_label(child, picture),
                }
            )

        name = child.sudo().preferred_name
        texts = {
            "back": _("Back to %(name)s's profile", name=name),
            "title": _("Pictures of %(name)s", name=name),
            "count": _("1 picture")
            if len(items) == 1
            else _("%(count)s pictures", count=len(items)),
            "empty": _("No pictures of %(name)s yet", name=name),
            "empty_hint": _(
                "You will find %(name)s's pictures here as soon as we receive them.",
                name=name,
            ),
            "empty_ended": _(
                "No pictures of %(name)s from the time of your sponsorship.",
                name=name,
            ),
            "ended": "",
        }
        if sponsorship.state == "terminated" and sponsorship.end_date:
            texts["ended"] = _(
                "Your sponsorship ended on %(date)s."
                " Here are the pictures up to that date.",
                date=format_date(request.env, sponsorship.end_date.date()),
            )
        counts = {
            c.id: len(c._my2_visible_pictures()) if c != child else len(pictures)
            for c in children
        }
        return request.render(
            "my_compassion.my2_child_pictures_page",
            {
                "child": child.sudo(),
                "children": children.sudo(),
                "pictures_count": counts,
                "pictures": items,
                "texts": texts,
                "per_page": PICTURES_PER_PAGE,
                "sponsorship": sponsorship.sudo(),
                "is_ended": sponsorship.state == "terminated",
                "is_pending": sponsorship.state in ("waiting", "mandate"),
            },
        )

    @http.route(
        "/my2/children/pictures/download",
        type="http",
        auth="user",
        website=True,
        sitemap=False,
    )
    def my2_download_child_pictures(self, **kwargs):
        """One picture (picture_id) or all the child's pictures as a zip."""
        partner = request.env.user.partner_id
        child_id = safe_int(kwargs.get("child_id"), None)
        child = self._get_child(partner, child_id)[0] if child_id else None
        if not child:
            raise NotFound()
        pictures = child._my2_visible_pictures().with_context(bin_size=False)
        picture_id = safe_int(kwargs.get("picture_id"), None)
        if picture_id is not None:
            picture = pictures.filtered(lambda p: p.id == picture_id)
            if not picture.fullshot:
                raise NotFound()
            file_name, raw = _file_name(child, picture, set())
            return request.make_response(
                raw,
                [
                    ("Content-Type", guess_mimetype(raw)),
                    ("Content-Disposition", content_disposition(file_name)),
                ],
            )

        pictures = pictures.filtered("fullshot")
        if not pictures:
            raise NotFound()
        buffer = io.BytesIO()
        used = set()
        with zipfile.ZipFile(buffer, "w") as archive:
            for picture in pictures:
                file_name, raw = _file_name(child, picture, used)
                # Pictures are already compressed: store them as they are.
                archive.writestr(file_name, raw, compress_type=zipfile.ZIP_STORED)
        name = re.sub(r"[^\w-]+", "_", child.preferred_name or "").strip("_")
        archive_name = _("Pictures_%(name)s.zip", name=name)
        return request.make_response(
            buffer.getvalue(),
            [
                ("Content-Type", "application/zip"),
                ("Content-Disposition", content_disposition(archive_name)),
            ],
        )
