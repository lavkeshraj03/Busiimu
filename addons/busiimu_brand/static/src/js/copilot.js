import { Component, onWillDestroy, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const examples = [
    "Show sales this month",
    "Show CRM leads",
    "Show shipments last week",
    "Show posted invoices",
    "Create a CRM lead named Website inquiry",
    "Draft a quotation for",
];

async function post(path, fields) {
    const response = await fetch(`/busiimu/nila/${path}`, {
        method: "POST",
        body: new URLSearchParams({ ...fields, csrf_token: odoo.csrf_token }),
    });
    const result = await response.json();
    if (!response.ok) {
        throw new Error(result.error || "Nila could not complete the request.");
    }
    return result;
}

class Nila extends Component {
    static template = "busiimu_brand.Nila";
    static path = "nila";

    setup() {
        this.actions = useService("action");
        this.examples = examples;
        this.Recognition = window.SpeechRecognition ?? window.webkitSpeechRecognition;
        this.canDictate = Boolean(
            this.Recognition?.available && "processLocally" in this.Recognition.prototype
        );
        this.state = useState({ command: "", result: null, pending: false, voice: "", voiceStatus: "", error: "" });
        onWillDestroy(() => {
            this.destroyed = true;
            if (this.recognition) {
                this.recognition.onend = null;
                this.recognition.onerror = null;
                this.recognition.onresult = null;
                this.recognition.abort();
            }
        });
    }

    useExample(example) {
        this.state.command = example;
    }

    async send() {
        const command = this.state.command.trim();
        if (!command || this.state.pending) {
            return;
        }
        this.state.result = null;
        await this.run("command", { command });
    }

    async confirm() {
        const approval = this.state.result;
        if (approval?.kind === "approval" && !this.state.pending) {
            await this.run("confirm", { token: approval.token });
        }
    }

    async run(path, fields) {
        this.state.error = "";
        this.state.pending = true;
        try {
            this.state.result = await post(path, fields);
        } catch (error) {
            this.state.error = error instanceof SyntaxError ? "Refresh the workspace and try again." : error.message;
        } finally {
            this.state.pending = false;
        }
    }

    async dictate() {
        if (this.state.voice === "listening") {
            this.recognition.stop();
            return;
        }
        if (!this.canDictate || this.state.voice) {
            return;
        }
        this.state.voice = "preparing";
        this.state.voiceStatus = "Preparing on-device English dictation…";
        try {
            const options = { langs: ["en-US"], processLocally: true };
            let availability = await this.Recognition.available(options);
            if (availability === "downloadable" && this.Recognition.install) {
                this.state.voiceStatus = "Installing the browser’s English speech pack…";
                if (await this.Recognition.install(options)) {
                    availability = "available";
                }
            }
            if (this.destroyed) {
                return;
            }
            if (availability !== "available") {
                throw new Error("On-device dictation is unavailable. You can type the command.");
            }
            const recognition = new this.Recognition();
            this.recognition = recognition;
            recognition.lang = "en-US";
            recognition.processLocally = true;
            recognition.onresult = (event) => {
                this.state.command = event.results[0][0].transcript.slice(0, 280);
                this.state.voiceStatus = "Review your transcript, then run the command.";
            };
            recognition.onerror = () => {
                this.state.voiceStatus = "Could not capture speech. Check microphone access or type your command.";
            };
            recognition.onend = () => {
                this.state.voice = "";
                if (this.state.voiceStatus === "Listening…") {
                    this.state.voiceStatus = "Dictation ended. You can try again or type your command.";
                }
                this.recognition = null;
            };
            recognition.start();
            this.state.voice = "listening";
            this.state.voiceStatus = "Listening…";
        } catch (error) {
            this.state.voice = "";
            this.state.voiceStatus = error.message || "On-device dictation is unavailable.";
        }
    }

    openRecord(record) {
        return this.actions.doAction({
            type: "ir.actions.act_window",
            name: record.name,
            res_model: record.model,
            res_id: record.id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("busiimu_brand.nila", Nila);
