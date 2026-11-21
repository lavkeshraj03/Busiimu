import { router, startRouter } from "@web/core/browser/router";
import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";

export const workspace = "/busiimu";

function replacePrefix(path, prefix, target) {
    const suffix = path.slice(prefix.length);
    if (path.startsWith(prefix) && (!suffix || "/?#".includes(suffix[0]))) {
        return target + suffix;
    }
    return path;
}

patch(router, {
    stateToUrl(state) {
        return replacePrefix(super.stateToUrl(state), "/odoo", workspace);
    },
    urlToState(url) {
        const path = replacePrefix(url.pathname, workspace, "/odoo");
        if (path === url.pathname) {
            return super.urlToState(url);
        }
        const compatibleUrl = new URL(url);
        compatibleUrl.pathname = path;
        return super.urlToState(compatibleUrl);
    },
});

const currentHref = browser.location.pathname + browser.location.search + browser.location.hash;
const brandedHref = replacePrefix(currentHref, "/odoo", workspace);
if (currentHref !== brandedHref) {
    browser.history.replaceState(browser.history.state, "", brandedHref);
}
if (browser.location.pathname === workspace || browser.location.pathname.startsWith(workspace + "/")) {
    startRouter();
    // Associate the initial launcher entry with a route state for browser Back.
    if (!browser.history.state?.nextState) {
        browser.history.replaceState(
            { ...browser.history.state, nextState: router.current }, "", browser.location.href
        );
    }
}

patch(NavBar.prototype, {
    getMenuItemHref(menu) {
        return replacePrefix(super.getMenuItemHref(menu), "/odoo", workspace);
    },
});
