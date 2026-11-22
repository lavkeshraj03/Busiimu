import re
from base64 import b64decode, b64encode

from markupsafe import Markup

from odoo import Command, _, api, fields, models
from odoo.tools import file_open


_LEGACY_BOT = re.compile(r"\bodoo\s*bot\b", re.IGNORECASE)


class ConfigParameter(models.Model):
    _inherit = "ir.config_parameter"

    @api.model
    def _apply_busiimu_identity(self):
        # Only change known upstream defaults on upgrade.
        if self.get_param("web.web_app_name") in (False, "Odoo"):
            self.set_param("web.web_app_name", "Busiimu")

        self._brand_discuss_bot()
        companies = self.env["res.company"].search([
            ("email_secondary_color", "in", ["#875A7B", "#875a7b", "#714B67", "#714b67"]),
        ])
        companies.write({"email_secondary_color": "#08745a"})

        self._brand_stock_sign_in_templates()

        notification_group = self.env.ref("mail.group_mail_notification_type_inbox")
        if notification_group.name == "Receive notifications in Odoo":
            notification_group.name = "Receive notifications in Busiimu"


    @api.model
    def _apply_busiimu_accounting_access(self):
        # Provision the initial administrator once. Existing users and role definitions
        # retain the permissions assigned by administrators.
        key = "busiimu.accounting_admin_configured"
        admin = self.env.ref("base.user_admin")
        if not self.get_param(key) and admin.with_user(admin).has_group("account.group_account_manager"):
            accountant = self.env.ref("account.group_account_user")
            admin.write({"group_ids": [Command.link(accountant.id)]})
            self.set_param(key, "1")

    @api.model
    def _brand_discuss_bot(self):
        bot = self.env.ref("base.partner_root")
        if _LEGACY_BOT.fullmatch(bot.name or "") or (bot.name == "Busiimu Bot" and not bot.image_1920):
            with file_open("busiimu_brand/static/img/app-192.png", "rb") as icon:
                bot.write({"name": "Busiimu Bot", "image_1920": b64encode(icon.read())})

        announcement = self.env.ref("mail.module_install_notification", raise_if_not_found=False)
        if announcement and announcement.subject == "Welcome to Odoo!":
            announcement.subject = "Welcome to Busiimu!"

        chats = self.env["discuss.channel"].search([
            ("channel_type", "=", "chat"), ("channel_member_ids.partner_id", "=", bot.id),
        ])
        for chat in chats:
            labels = (chat.name or "").split(", ")
            renamed = [bot.name if _LEGACY_BOT.fullmatch(label) else label for label in labels]
            if renamed != labels:
                chat.name = ", ".join(renamed)
        for member in chats.channel_member_ids:
            if _LEGACY_BOT.fullmatch(member.custom_channel_name or ""):
                member.custom_channel_name = bot.name

        messages = self.env["mail.message"].search([
            ("author_id", "=", bot.id), ("model", "=", "discuss.channel"),
            ("body", "ilike", "odoo"),
        ])
        for message in messages:
            body = self._brand_bot_copy(message.body)
            if body != message.body:
                message.body = body

    @api.model
    def _brand_bot_copy(self, body):
        return _LEGACY_BOT.sub("Busiimu Bot", body).replace(
            "Odoo's chat helps employees collaborate efficiently.",
            "Busiimu Discuss helps employees collaborate efficiently.",
        ).replace("Enjoy exploring Odoo!", "Enjoy exploring Busiimu!")

    @api.model
    def _brand_stock_sign_in_templates(self):
        footer = re.compile(
            r'<a\b(?=[^>]*https?://www\.odoo\.com\?utm_source=db)[^>]*>Odoo</a>'
        )
        for xml_id in (
            "auth_signup.set_password_email",
            "auth_signup.mail_template_user_signup_account_created",
            "auth_signup.portal_set_password_email",
        ):
            template = self.env.ref(xml_id, raise_if_not_found=False)
            if not template:
                continue
            body = footer.sub("<span>Busiimu</span>", template.body_html or "")
            for old, new in (
                ("Welcome to Odoo", "Welcome to Busiimu"),
                ("connect on Odoo.", "sign in to Busiimu."),
                ("Your Odoo domain is:", "Your Busiimu workspace is at"),
                ("http://yourcompany.odoo.com", "https://example.com"),
                (">OdooBot</t>", ">Busiimu Bot</t>"),
                (
                    "Never heard of Odoo? It’s an all-in-one business software loved by 12+ million users. "
                    "It will considerably improve your experience at work and increase your productivity.",
                    "Use Busiimu to work with your team.",
                ),
                ("Enjoy Odoo!", "Welcome aboard."),
            ):
                body = body.replace(old, new)
            body = re.sub(
                r"Have a look at the <a\b[^>]*www\.odoo\.com/page/tour[^>]*>Odoo Tour</a> to discover the tool\.",
                "",
                body,
            )
            subject = (template.subject or "").replace(
                "invites you to connect to Odoo", "invites you to sign in to Busiimu"
            )
            values = {}
            if subject != (template.subject or ""):
                values["subject"] = subject
            if body != (template.body_html or ""):
                values["body_html"] = body
            if values:
                template.write(values)


class ResUsers(models.Model):
    _inherit = "res.users"

    def _init_odoobot(self):
        self.ensure_one()
        bot = self.env.ref("base.partner_root")
        channel = self.env["discuss.channel"]._get_or_create_chat([bot.id, self.partner_id.id])
        channel.sudo().message_post(
            author_id=bot.id,
            body=Markup("%s<br/><b>%s</b> <span>:)</span>")
            % (
                _("Welcome to Busiimu Discuss. I can help you try its messaging features."),
                _("Try sending me an emoji."),
            ),
            message_type="comment",
            silent=True,
            subtype_xmlid="mail.mt_comment",
        )
        self.sudo().odoobot_state = "onboarding_emoji"
        return channel


class MailBot(models.AbstractModel):
    _inherit = "mail.bot"

    def _get_answer(self, channel, body, values, command=False):
        answer = super()._get_answer(channel, body, values, command=command)
        if answer:
            branded = self.env["ir.config_parameter"]._brand_bot_copy(answer)
            answer = Markup(branded) if isinstance(answer, Markup) else branded
        return answer


class ResCompany(models.Model):
    _inherit = "res.company"

    email_secondary_color = fields.Char(default="#08745a")


class AvatarMixin(models.AbstractModel):
    _inherit = "avatar.mixin"

    def _avatar_generate_svg(self):
        avatar = b64decode(super()._avatar_generate_svg())
        palette = (b"#235b79", b"#08745a", b"#123653", b"#a65203")
        color = palette[self.id % len(palette)]
        return b64encode(re.sub(rb'fill="hsl\([^"]+\)"', b'fill="' + color + b'"', avatar, count=1))
