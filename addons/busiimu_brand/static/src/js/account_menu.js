import { registry } from "@web/core/registry";
import "@web/webclient/user_menu/user_menu_items";

const accountMenu = registry.category("user_menuitems");
accountMenu.remove("odoo_account");
accountMenu.remove("support");
