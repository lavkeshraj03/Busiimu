"""Initialize the brand and administrator on a fresh database once."""

import base64
import os

from odoo.tools import file_open


parameters = env["ir.config_parameter"].sudo()
if not parameters.get_param("busiimu.initial_setup_complete"):
    admin = env.ref("base.user_admin").sudo()
    admin.write({"password": os.environ["BUSIIMU_ERP_INITIAL_PASSWORD"]})
    company = env.ref("base.main_company").sudo()
    company.write({"name": "Busiimu"})
    parameters.set_param("busiimu.initial_setup_complete", "1")
    env.cr.commit()


bot = env.ref("base.partner_root").sudo()
if bot.name == "OdooBot":
    with file_open("busiimu_brand/static/img/icon.png", "rb") as icon:
        bot.write({"name": "Busiimu Bot", "image_1920": base64.b64encode(icon.read())})
    env.cr.commit()
