{
    "name": "Busiimu Workspace",
    "summary": "Busiimu sign-in, navigation and workspace design",
    "version": "19.0.1.6.0",
    "category": "Hidden",
    "author": "Busiimu",
    "depends": ["account", "base_setup", "mail_bot", "portal", "spreadsheet_dashboard", "web"],
    "license": "LGPL-3",
    "data": ["views/branding.xml", "views/surfaces.xml", "views/app_catalog.xml", "views/accounting.xml"],
    "assets": {
        "web._assets_primary_variables": [
            ("prepend", "busiimu_brand/static/src/scss/palette.scss"),
        ],
        "web.assets_frontend": [
            "busiimu_brand/static/src/scss/login.scss",
        ],
        "spreadsheet.o_spreadsheet": [
            "busiimu_brand/static/src/xml/dashboard.xml",
        ],
        "web.assets_backend": [
            "busiimu_brand/static/src/scss/workspace.scss",
            "busiimu_brand/static/src/xml/navbar.xml",
            "busiimu_brand/static/src/js/title.js",
            "busiimu_brand/static/src/js/workspace_router.js",
            "busiimu_brand/static/src/js/launcher.js",
            "busiimu_brand/static/src/xml/launcher.xml",
            "busiimu_brand/static/src/scss/launcher.scss",
            "busiimu_brand/static/src/js/account_menu.js",
            "busiimu_brand/static/src/xml/edition.xml",
            "busiimu_brand/static/src/js/workspace_surfaces.js",
            "busiimu_brand/static/src/xml/workspace_surfaces.xml",
            "busiimu_brand/static/src/scss/workspace_surfaces.scss",
            "busiimu_brand/static/src/scss/catalog_dashboard.scss",
            "busiimu_brand/static/src/scss/accounting.scss",
            "busiimu_brand/static/src/xml/accounting.xml",
        ],
    },
}
