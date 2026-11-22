import { PosConfig } from "@point_of_sale/app/models/pos_config";
import { patch } from "@web/core/utils/patch";

patch(PosConfig.prototype, {
    get receiptCompanyLogoUrl() {
        return this.company_id.uses_default_logo
            ? "/busiimu_brand/static/img/wordmark.png"
            : super.receiptCompanyLogoUrl;
    },
});
