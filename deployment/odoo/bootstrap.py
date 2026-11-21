"""Initialize the brand and administrator on a fresh database once."""

import os


parameters = env["ir.config_parameter"].sudo()
if not parameters.get_param("busiimu.initial_setup_complete"):
    admin = env.ref("base.user_admin").sudo()
    admin.write({"password": os.environ["BUSIIMU_ERP_INITIAL_PASSWORD"]})
    company = env.ref("base.main_company").sudo()
    company.write({"name": "Busiimu"})
    parameters.set_param("busiimu.initial_setup_complete", "1")
    env.cr.commit()
