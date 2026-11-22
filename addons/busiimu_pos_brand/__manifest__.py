{
    "name": "Busiimu Point of Sale design",
    "summary": "Busiimu register, checkout, and customer display",
    "version": "19.0.1.0.1",
    "category": "Hidden",
    "author": "Busiimu",
    "depends": ["busiimu_brand", "point_of_sale"],
    "auto_install": True,
    "license": "LGPL-3",
    "data": ["views/pos.xml"],
    "assets": {
        "web.assets_backend": ["busiimu_pos_brand/static/src/dashboard.scss"],
        "web.assets_frontend": ["busiimu_pos_brand/static/src/ticket.scss"],
        "point_of_sale._assets_pos": [
            "busiimu_pos_brand/static/src/pos.scss",
            "busiimu_pos_brand/static/src/pos.xml",
            "busiimu_pos_brand/static/src/pos_logo.js",
        ],
        "point_of_sale.customer_display_assets": [
            "busiimu_pos_brand/static/src/display.scss",
            "busiimu_pos_brand/static/src/display.xml",
        ],
    },
}
