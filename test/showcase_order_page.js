/**
 * Runs showcase-order.js on a stand-in for the profile page.
 *
 * Usage: node showcase_order_page.js SCRIPT STEPS
 *
 * STEPS is a JSON list of what happens on the page, see `actions` below.
 * Prints the requests that were made and the message that is shown, as JSON.
 */
"use strict";

const path = require("node:path");

/** The few parts of a DOM element that the script uses. */
class FakeElement {
    constructor(dataset = {}, children = []) {
        this.dataset = dataset;
        this.children = children;
        this.parentElement = null;
        this.className = "";
        this.textContent = "";
        this.classList = {
            contains: (name) => this.className.split(" ").includes(name),
        };
        children.forEach((child) => {
            child.parentElement = this;
        });
    }

    sibling(offset) {
        const all = this.parentElement.children;
        return all[all.indexOf(this) + offset] || null;
    }

    get previousElementSibling() {
        return this.sibling(-1);
    }

    get nextElementSibling() {
        return this.sibling(1);
    }

    get nextSibling() {
        return this.sibling(1);
    }

    insertBefore(node, reference) {
        this.children.splice(this.children.indexOf(node), 1);
        const index = reference
            ? this.children.indexOf(reference)
            : this.children.length;
        this.children.splice(index, 0, node);
    }

    /** Every row stands in for its own handle. */
    closest() {
        return this;
    }
}

function makeList(kind) {
    const rows = ["1", "2", "3", "4"].map((id) => new FakeElement({ id }));
    return new FakeElement({ reorder: kind, url: "/reorder" }, rows);
}

const lists = {
    games: makeList("games"),
    achievements: makeList("achievements"),
};
const status = new FakeElement();
const listeners = {};
const requests = [];
const waiting = [];

function addEventListener(type, listener) {
    listeners[type] = listener;
}

globalThis.document = {
    querySelector: () => status,
    querySelectorAll: () => [],
    addEventListener,
};
globalThis.window = { addEventListener };
globalThis.fetch = (url, options) => {
    requests.push({
        kind: options.body.get("kind"),
        order: options.body.getAll("order"),
        keepalive: options.keepalive,
    });
    return new Promise((resolve, reject) => {
        waiting.push({ resolve, reject });
    });
};

function findRow(kind, id) {
    return lists[kind].children.find((row) => row.dataset.id === id);
}

const actions = {
    /** Presses an arrow key on the handle of a row. */
    press(kind, id, key) {
        const target = findRow(kind, id);
        listeners.keydown({ key, target, preventDefault() {} });
    },
    /** Puts a row last without letting go of it, as a drag does. */
    dragToEnd(kind, id) {
        lists[kind].insertBefore(findRow(kind, id), null);
    },
    /** Answers the oldest open request with a status code. */
    respond(code) {
        waiting.shift().resolve({ status: code });
    },
    /** Lets the oldest open request fail without an answer. */
    disconnect() {
        waiting.shift().reject(new TypeError("Failed to fetch"));
    },
    /** Leaves the page. */
    leave() {
        listeners.pagehide({});
    },
};

async function main() {
    require(path.resolve(process.argv[2]));
    for (const [name, ...args] of JSON.parse(process.argv[3])) {
        actions[name](...args);
        // Lets the promises of the script settle.
        await new Promise((resolve) => setImmediate(resolve));
    }
    const message = { text: status.textContent, classes: status.className };
    console.log(JSON.stringify({ requests, message }));
}

main();
