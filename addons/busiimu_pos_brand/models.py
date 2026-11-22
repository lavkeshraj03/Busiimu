from odoo import api, models


class Company(models.Model):
    _inherit = "res.company"

    @api.model
    def _load_pos_data_fields(self, config):
        return [*super()._load_pos_data_fields(config), "uses_default_logo"]


class PosConfig(models.Model):
    _inherit = "pos.config"

    def _get_customer_display_data(self):
        return {
            **super()._get_customer_display_data(),
            "uses_default_logo": self.company_id.uses_default_logo,
        }
