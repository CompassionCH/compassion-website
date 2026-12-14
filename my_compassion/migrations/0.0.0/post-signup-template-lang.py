##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    @author: Noé Berdoz <nberdoz@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import logging

_logger = logging.getLogger(__name__)

# partner.communication.job has no `lang` field, so `{{object.lang}}` makes the
# template fail to render. Same fix as 18.0.1.0.17, for databases that installed
# my_compassion at 18.0.1.0.17 or later and so got the dead expression from the
# noupdate data file without running that migration. In 0.0.0 it runs on every
# version change, whatever version such a database is at; once the templates are
# fixed it matches nothing.


def migrate(cr, version):
    cr.execute(
        """
        UPDATE mail_template t
           SET lang = replace(t.lang, 'object.lang', 'object.partner_id.lang')
          FROM ir_model m
         WHERE m.id = t.model_id
           AND m.model = 'partner.communication.job'
           AND t.lang LIKE '%%object.lang%%'
           AND t.lang NOT LIKE '%%partner_id.lang%%'
        RETURNING t.id
        """
    )
    fixed = [row[0] for row in cr.fetchall()]
    if fixed:
        _logger.info("fixed dead lang expression on mail templates %s", fixed)
