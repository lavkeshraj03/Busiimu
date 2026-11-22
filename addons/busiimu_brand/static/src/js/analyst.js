import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

class AskBusiimu extends Component {
    static template = "busiimu_brand.AskBusiimu";
    static path = "ask-busiimu";

    setup() {
        this.state = useState({
            config: null, question: "overview", fromDate: "", toDate: "",
            report: null, answer: null, model: "", pending: false, error: "",
        });
        onWillStart(async () => {
            try {
                const response = await fetch("/busiimu/analyst/status", { cache: "no-store" });
                if (!response.ok) {
                    throw new Error("Analyst unavailable");
                }
                const config = await response.json();
                Object.assign(this.state, { config, fromDate: config.from_date, toDate: config.to_date });
            } catch {
                this.state.error = _t("Could not open Ask Busiimu. Refresh the page to try again.");
            }
        });
    }

    async analyze() {
        if (!this.state.config?.enabled || this.state.pending) {
            return;
        }
        Object.assign(this.state, { pending: true, report: null, answer: null, model: "", error: "" });
        try {
            const response = await fetch("/busiimu/analyst/report", {
                method: "POST",
                body: new URLSearchParams({
                    csrf_token: odoo.csrf_token,
                    question: this.state.question,
                    from_date: this.state.fromDate,
                    to_date: this.state.toDate,
                }),
            });
            const data = await response.json();
            this.state.report = data.report ?? null;
            this.state.answer = data.answer ?? null;
            this.state.model = data.model ?? "";
            if (!response.ok) {
                const messages = {
                    invalid_date_range: _t("Choose an ordered range of up to 90 days ending today or earlier."),
                    invalid_question: _t("Choose one of the available questions."),
                    rate_limited: _t("The AI request limit was reached. Try again later."),
                    provider_unavailable: _t("Gemini is temporarily unavailable. You can still review the source report."),
                    forbidden: _t("Your session or access has changed. Sign in again to continue."),
                };
                this.state.error = messages[data.error] || _t("Could not generate a response. Try again.");
            }
        } catch {
            this.state.error = _t("Could not load the report. Try again.");
        } finally {
            this.state.pending = false;
        }
    }
}

registry.category("actions").add("busiimu_brand.analyst", AskBusiimu);
