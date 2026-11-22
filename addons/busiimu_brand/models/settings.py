from urllib.parse import urlsplit

from odoo import api, models, release


_HELP_HOST = "www.busiimu.com"
_UPSTREAM_HOSTS = {"odoo.com", "www.odoo.com"}
_HELP_VERSION = release.major_version.replace("~", "-") if release.version_info[3] == release.FINAL else "master"


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type != "form":
            return arch, view

        for xpath, attribute in (
            ("//setting[@documentation]", "documentation"),
            ("//widget[@name='documentation_link'][@path]", "path"),
            ("//a[@href]", "href"),
        ):
            for node in arch.xpath(xpath):
                reference = urlsplit(node.get(attribute))
                if reference.hostname in _UPSTREAM_HOSTS and reference.scheme in ("", "http", "https"):
                    reference = reference._replace(scheme="https", netloc=_HELP_HOST)
                elif (
                    attribute != "href" and not reference.scheme and not reference.netloc
                    and reference.path.startswith("/")
                ):
                    path = reference.path
                    if not path.startswith("/documentation/"):
                        path = f"/documentation/{_HELP_VERSION}{path}"
                    reference = reference._replace(scheme="https", netloc=_HELP_HOST, path=path)
                else:
                    continue
                node.set(attribute, reference.geturl())
        return arch, view
