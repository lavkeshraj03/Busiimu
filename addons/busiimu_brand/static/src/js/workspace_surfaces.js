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
        await super.loadView({ ...props, useSampleModel: false });

        // Sales and Inventory can supply their own empty-state components.
        const helpers = this.componentProps?.Renderer?.components;
        for (const name of ["SaleActionHelper", "StockActionHelper"]) {
            if (helpers?.[name]) {
                helpers[name].template = ActionHelper.template;
            }
        }
    },
});
