{
    "name": "Busiimu Workspace",
    "summary": "Busiimu sign-in, navigation and workspace design",
    "version": "19.0.1.1.0",
    "category": "Hidden",
    "author": "Busiimu",
    "depends": ["base_setup", "mail_bot", "portal", "web"],
    "license": "LGPL-3",
    "data": ["views/branding.xml", "views/surfaces.xml"],
    "assets": {
        "web.assets_frontend": [
            "busiimu_brand/static/src/scss/login.scss",
        ],
        "web.assets_backend": [
            "busiimu_brand/static/src/scss/workspace.scss",
            "busiimu_brand/static/src/xml/navbar.xml",
            "busiimu_brand/static/src/js/title.js",
            "busiimu_brand/static/src/js/account_menu.js",
            "busiimu_brand/static/src/xml/edition.xml",
        ],
    },
}
