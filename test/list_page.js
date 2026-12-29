/**
 * Runs pagination.js and the script of a page on a stand-in for that page.
 *
 * Usage: node list_page.js STEPS SCRIPT...
 *
 * STEPS starts with a JSON object that maps the ID of each element to its
 * value, and has the attributes of the cards under "cards". After that come
 * [ID, event, value] lists. Prints what the page shows then, as JSON.
 */
"use strict";

const fs = require("node:fs");
const vm = require("node:vm");

/** The few parts of a DOM element that the scripts use. */
class FakeElement {
    constructor(attributes = {}, value = "") {
        this.attributes = attributes;
        this.value = value;
        this.children = [];
        this.listeners = {};
        this.hidden = false;
        this.disabled = false;
        this.style = {};
        this.textContent = "";
        const classes = new Set();
        this.classList = {
            add: (name) => classes.add(name),
            remove: (name) => classes.delete(name),
            contains: (name) => classes.has(name),
        };
    }

    getAttribute(name) {
        return this.attributes[name] ?? null;
    }

    addEventListener(type, listener) {
        this.listeners[type] = listener;
    }

    querySelectorAll() {
        return this.cards;
    }

    appendChild(node) {
        this.children = this.children.filter((child) => child !== node);
        this.children.push(node);
    }

    scrollIntoView() {}

    get isShown() {
        return !(
            this.hidden ||
            this.style.display === "none" ||
            this.classList.contains("hidden")
        );
    }
}

const [{ cards, ...values }, ...steps] = JSON.parse(process.argv[2]);
const elements = Object.fromEntries(
    Object.entries(values).map(([id, value]) => [
        id,
        new FakeElement({}, value),
    ]),
);
for (const element of Object.values(elements)) {
    element.cards = cards.map((attributes) => new FakeElement(attributes));
}

const context = vm.createContext({
    document: { getElementById: (id) => elements[id] || null },
});
for (const script of process.argv.slice(3)) {
    vm.runInContext(fs.readFileSync(script, "utf8"), context);
}
for (const [id, event, value] of steps) {
    elements[id].value = value;
    elements[id].listeners[event]();
}

const container = Object.values(elements).find((item) => item.children.length);
console.log(
    JSON.stringify({
        cards: container.children
            .filter((item) => item.isShown && "data-name" in item.attributes)
            .map((item) => item.attributes["data-name"]),
        shown: Object.keys(elements).filter((id) => elements[id].isShown),
        info: elements["page-info"].textContent,
    }),
);
