import { patch } from "@web/core/utils/patch";
import { ActionHelper } from "@web/views/action_helper";
import { View } from "@web/views/view";
import { SettingsBlock } from "@web/webclient/settings_form_view/settings/settings_block";
import { SettingsPage } from "@web/webclient/settings_form_view/settings/settings_page";
import { UserMenu } from "@web/webclient/user_menu/user_menu";

ActionHelper.template = "busiimu_brand.EmptyView";
SettingsBlock.template = "busiimu_brand.SettingsSection";
SettingsPage.template = "busiimu_brand.SettingsPage";
UserMenu.template = "busiimu_brand.ProfileMenu";

patch(View.prototype, {
    async loadView(props) {
        const model = props.resModel ?? "";
        const financeClass = model.startsWith("account.") ? "busiimu-finance-view" : "";
        const posClass = model.startsWith("pos.") || model === "report.pos.order" ? "busiimu-pos-admin" : "";
        await super.loadView({
            ...props,
            className: [props.className, financeClass, posClass].filter(Boolean).join(" "),
            useSampleModel: false,
        });

        // Sales and Inventory can supply their own empty-state components.
        const helpers = this.componentProps?.Renderer?.components;
        for (const name of ["SaleActionHelper", "StockActionHelper"]) {
            if (helpers?.[name]) {
                helpers[name].template = ActionHelper.template;
            }
        }
    },
});
