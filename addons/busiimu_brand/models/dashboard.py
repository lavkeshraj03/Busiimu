"""Brand the standard Sales report without modifying saved workbooks."""

import json
from functools import lru_cache

from odoo import models
from odoo.tools import file_open


_SALES_DASHBOARD = "spreadsheet_dashboard_sale.spreadsheet_dashboard_sales"
_SALES_WORKBOOK = "spreadsheet_dashboard_sale/data/files/sales_dashboard.json"
_SALES_SAMPLE = "spreadsheet_dashboard_sale/data/files/sales_sample_dashboard.json"


@lru_cache(maxsize=1)
def _original_sales_workbook():
    with file_open(_SALES_WORKBOOK) as file:
        return json.load(file)


def _style_sales_dashboard(snapshot):
    for style in snapshot["styles"].values():
        if style.get("textColor", "").lower() == "#01666b":
            style["textColor"] = "#081e3a"

    for figure in snapshot["sheets"][0]["figures"]:
        chart = figure.get("data", {})
        chart_type = chart.get("type")
        if chart_type == "scorecard":
            chart["background"] = "#eef7f4" if chart.get("background") == "#EFF6FF" else "#fff4e5"
            chart["title"]["color"] = "#081e3a"
            chart["baselineColorUp"] = "#08745a"
            chart["baselineColorDown"] = "#a83b24"
        elif chart_type in ("line", "odoo_line"):
            chart["background"] = "#ffffff"
            chart["dataSets"][0]["backgroundColor"] = "#08745a"
            chart["fillArea"] = False


class SpreadsheetDashboard(models.Model):
    _inherit = "spreadsheet.dashboard"

    def _get_serialized_readonly_dashboard(self):
        serialized = super()._get_serialized_readonly_dashboard()
        if self == self.env.ref(_SALES_DASHBOARD, raise_if_not_found=False):
            # Match the shipped workbook before applying presentation defaults.
            # Administrators can customize this record and keep their own design.
            if json.loads(self.spreadsheet_data) == _original_sales_workbook():
                payload = json.loads(serialized)
                _style_sales_dashboard(payload["snapshot"])
                return json.dumps(payload)
        return serialized

    def _get_sample_dashboard(self):
        sample = super()._get_sample_dashboard()
        if sample and self.sample_dashboard_file_path == _SALES_SAMPLE:
            _style_sales_dashboard(sample)
        return sample
