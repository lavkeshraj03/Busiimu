import { Component, useState } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { router } from "@web/core/browser/router";
import { rpcBus } from "@web/core/network/rpc";
import { useBus } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { WebClient } from "@web/webclient/webclient";
import { workspace } from "./workspace_router";

const appIcons = {
    account: ["balance-scale", "gold"],
    base_setup: ["cog", "blue"],
    calendar: ["calendar", "blue"],
    contacts: ["address-book", "green"],
    crm: ["bullseye", "green"],
    hr: ["users", "blue"],
    mail: ["comments", "blue"],
    mrp: ["industry", "gold"],
    point_of_sale: ["shopping-basket", "gold"],
    project: ["tasks", "green"],
    purchase: ["shopping-cart", "gold"],
    sale: ["line-chart", "blue"],
    sale_management: ["line-chart", "blue"],
    spreadsheet_dashboard: ["th-large", "green"],
    stock: ["cubes", "green"],
    website: ["globe", "blue"],
};

class WorkspaceLauncher extends Component {
    static template = "busiimu_brand.Launcher";
    static props = { apps: Array, open: Function };

    setup() {
        this.state = useState({ search: "" });
    }

    get visibleApps() {
        const search = this.state.search.trim().toLocaleLowerCase();
        return this.props.apps.filter((app) => app.name.toLocaleLowerCase().includes(search));
    }

    icon = appIcon;
    isNila = isNila;
}

function isNila(app) {
    return app.xmlid === "busiimu_brand.menu_nila";
}

function appIcon(app) {
    if (app.xmlid === "base.menu_administration") {
        return ["cog", "blue"];
    }
    const module = app.xmlid?.split(".")[0];
    return appIcons[module] || ["th-large", "blue"];
}

class WorkspaceRail extends Component {
    static template = "busiimu_brand.AppRail";
    static props = { apps: Array, open: Function, active: { type: Number, optional: true } };

    icon = appIcon;
    isNila = isNila;
}

function isHome() {
    return browser.location.pathname.replace(/\/$/, "") === workspace
        && !router.current.action && !router.current.menu_id && !router.current.model;
}

WebClient.components = { ...WebClient.components, WorkspaceLauncher, WorkspaceRail };
patch(WebClient.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.busiimuHome = isHome();
        this.state.busiimuApp = this.menuService.getCurrentApp()?.id;
        useBus(this.env.bus, "MENUS:APP-CHANGED", () => {
            this.state.busiimuHome = false;
            this.state.busiimuApp = this.menuService.getCurrentApp()?.id;
        });
    },

    async loadRouterState() {
        this.state.busiimuHome = isHome();
        if (this.state.busiimuHome) {
            this.title.setParts({ action: null });
            return;
        }
        const result = await super.loadRouterState(...arguments);
        this.state.busiimuApp = this.menuService.getCurrentApp()?.id;
        return result;
    },

    async openWorkspaceApp(app) {
        await this.menuService.selectMenu(app);
        this.state.busiimuHome = false;
    },

    registerServiceWorker() {
        if (!navigator.serviceWorker) {
            return;
        }
        navigator.serviceWorker.register("/web/service-worker.js", { scope: workspace })
            .then((registration) => {
                const worker = registration.installing || registration.waiting || registration.active;
                if (worker?.state === "activated") {
                    this.serviceWorkerActivatedDeferred.resolve();
                } else {
                    worker?.addEventListener("statechange", (event) => {
                        if (event.target.state === "activated") {
                            this.serviceWorkerActivatedDeferred.resolve();
                        }
                    });
                }
                navigator.serviceWorker.ready.then(() => {
                    if (!navigator.serviceWorker.controller) {
                        rpcBus.trigger("CLEAR-CACHES");
                    }
                });
            })
            .catch((error) => console.error("Workspace service worker registration failed", error));
    },
});
