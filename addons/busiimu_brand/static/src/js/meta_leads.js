import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class MetaLeadAds extends Component {
    static template = "busiimu_brand.MetaLeadAds";
    static path = "meta-lead-ads";

    setup() {
        this.action = useService("action");
        this.state = useState({ info: null, error: "", notice: "", pending: false, edit: false });
        onWillStart(() => this.send("status"));
    }

    async send(endpoint, values) {
        this.state.pending = true;
        this.state.error = "";
        this.state.notice = "";
        try {
            const options = values
                ? { method: "POST", body: new URLSearchParams({
                    ...values, company_id: this.state.info.company_id, csrf_token: odoo.csrf_token,
                }) }
                : {};
            const response = await fetch(`/busiimu/meta-leads/${endpoint}`, options);
            const info = await response.json();
            if (!response.ok) {
                throw new Error(info.error || "The request could not be completed.");
            }
            this.state.info = info;
            this.state.edit = false;
            if (info.queued) this.state.notice = "Sync requested. Refresh the status in a moment.";
            if (endpoint === "connect") this.state.notice = "Page connected. Lead sync starts automatically.";
        } catch (error) {
            this.state.error = error instanceof SyntaxError ? "Refresh the workspace and try again." : error.message;
        } finally {
            this.state.pending = false;
        }
    }

    async connect(event) {
        const form = event.currentTarget;
        const credentials = Object.fromEntries(new FormData(form));
        form.elements.app_secret.value = "";
        form.elements.page_token.value = "";
        await this.send("connect", credentials);
    }

    viewLeads() {
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: "Meta leads",
            res_model: "crm.lead",
            views: [[false, "list"], [false, "form"]],
            domain: [["company_id", "=", this.state.info.company_id], ["meta_lead_id", "!=", false]],
        });
    }

    get lastSync() {
        return this.state.info?.last_sync ? new Date(this.state.info.last_sync).toLocaleString() : "Waiting for first sync";
    }

    get connectionStatus() {
        return {
            ready: "Connected",
            permission: "Review Meta access or reconnect",
            retry: "Sync delayed",
        }[this.state.info?.status];
    }
}

registry.category("actions").add("busiimu_brand.meta_leads", MetaLeadAds);
