/**
 * Runs the showcase scripts on a stand-in for the edit profile page.
 *
 * Usage: node showcase_order_page.js STEPS SCRIPT...
 *
 * STEPS is a JSON list of what happens on the page, see `actions` below.
 * Prints the requests that were made and what the page shows then, as JSON.
 */
"use strict";

const path = require("node:path");

/** The few parts of a DOM element that the scripts use. */
class FakeElement {
    constructor(dataset = {}, children = []) {
        this.dataset = dataset;
        this.children = children;
        this.parentElement = null;
        this.className = "";
        this.textContent = "";
        this.hidden = false;
        this.style = {};
        this.classList = {
            contains: (name) => this.className.split(" ").includes(name),
            add() {},
            remove() {},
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

    /** Rows are 10 pixels high. */
    getBoundingClientRect() {
        const index = this.parentElement.children.indexOf(this);
        return { top: index * 10, height: 10 };
    }

    remove() {
        if (this.parentElement) {
            const all = this.parentElement.children;
            all.splice(all.indexOf(this), 1);
            this.parentElement = null;
        }
        this.removed = true;
    }

    appendChild(node) {
        this.insertBefore(node, null);
    }

    insertBefore(node, reference) {
        // Not there if the node was removed before.
        if (this.children.includes(node)) {
            this.children.splice(this.children.indexOf(node), 1);
        }
        node.parentElement = this;
        const index = reference
            ? this.children.indexOf(reference)
            : this.children.length;
        this.children.splice(index, 0, node);
    }

    /** Every row stands in for its own handle, form and button. */
    closest() {
        return this;
    }

    querySelector() {
        return this.children[0] || this;
    }

    contains(element) {
        return element === this;
    }

    focus() {
        document.activeElement = this;
    }
}

function makeList(kind) {
    const rows = ["1", "2", "3", "4"].map(
        (id) => new FakeElement({ id, removeName: `Item ${id}` }),
    );
    return new FakeElement(
        { reorder: kind, url: "/reorder", removeUrl: "/remove" },
        rows,
    );
}

const lists = {
    games: makeList("games"),
    achievements: makeList("achievements"),
};
const status = new FakeElement();
const removeStatus = new FakeElement();
const empty = new FakeElement({ id: "empty" });
empty.hidden = true;
const listeners = {};
const requests = [];
const waiting = [];

function addEventListener(type, listener) {
    listeners[type] = listener;
}

/** Returns the rows that are still on the page. */
function allRows() {
    return Object.values(lists).flatMap((list) => list.children);
}

const found = {
    "[data-reorder-status]": () => status,
    "[data-remove-status]": () => removeStatus,
    "[data-showcase-empty]": () => empty,
    "[data-reorder]": () =>
        Object.values(lists).find((list) => !list.removed) || null,
    "[data-remove-name] button, [data-showcase-empty] a": () =>
        allRows()[0] || empty,
};

globalThis.document = {
    activeElement: null,
    querySelector: (selector) => found[selector](),
    querySelectorAll: () => [],
    addEventListener,
};
globalThis.window = { addEventListener, innerHeight: 1000 };
globalThis.requestAnimationFrame = () => 0;
globalThis.cancelAnimationFrame = () => {};
globalThis.fetch = (url, options) => {
    requests.push({
        url,
        kind: options.body.get("kind"),
        id: options.body.get("id"),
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
    /** Presses the remove button of a row with the keyboard. */
    remove(kind, id) {
        const target = findRow(kind, id);
        target.focus();
        listeners.submit({ target, preventDefault() {} });
    },
    /** Moves the focus to another part of the page. */
    focusElsewhere() {
        document.activeElement = null;
    },
    /** Takes hold of the handle of a row. */
    grab(kind, id) {
        const target = findRow(kind, id);
        const clientY = target.getBoundingClientRect().top + 5;
        listeners.pointerdown({
            target,
            clientY,
            button: 0,
            pointerId: 1,
            preventDefault() {},
        });
    },
    /** Moves the pointer to the middle of a place in the list. */
    dragTo(place) {
        listeners.pointermove({ pointerId: 1, clientY: place * 10 - 5 });
    },
    /** Lets go of the row. */
    release() {
        listeners.pointerup({ pointerId: 1 });
    },
    /** Gives up on the drag. */
    escape() {
        listeners.keydown({ key: "Escape" });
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
    const [steps, ...scripts] = process.argv.slice(2);
    scripts.forEach((script) => require(path.resolve(script)));
    for (const [name, ...args] of JSON.parse(steps)) {
        actions[name](...args);
        // Lets the promises of the script settle.
        await new Promise((resolve) => setImmediate(resolve));
    }
    const focus = document.activeElement;
    console.log(
        JSON.stringify({
            requests,
            message: read(status),
            removeMessage: read(removeStatus),
            // The IDs of the rows, or null for a list that was taken away.
            lists: Object.fromEntries(
                Object.entries(lists).map(([kind, list]) => [
                    kind,
                    list.removed ? null : list.children.map(rowId).join(""),
                ]),
            ),
            withoutHandle: allRows()
                .filter((row) => row.hidden)
                .map(rowId),
            emptyShown: !empty.hidden,
            focus: focus && focus.dataset.id,
        }),
    );
}

function read(element) {
    return { text: element.textContent, classes: element.className };
}

function rowId(row) {
    return row.dataset.id;
}

main();
