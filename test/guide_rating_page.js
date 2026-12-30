/**
 * Runs guide-rating.js on a stand-in for a page with one guide.
 *
 * Usage: node guide_rating_page.js STEPS SCRIPT
 *
 * STEPS is a JSON list of what happens on the page, see `actions` below.
 * Prints the requests that were made and what the page shows then, as JSON.
 */
"use strict";

const path = require("node:path");

/** The few parts of a DOM element that the script uses. */
class FakeElement {
    constructor(dataset = {}) {
        this.dataset = dataset;
        this.childNodes = [];
        this.classes = new Set();
        this.attributes = {};
        this.listeners = {};
        this.classList = {
            toggle: (name, on) =>
                on ? this.classes.add(name) : this.classes.delete(name),
        };
    }

    get textContent() {
        return this.childNodes
            .map((node) => (node.childNodes ? node.textContent : node))
            .join("");
    }

    set textContent(text) {
        this.childNodes = [String(text)];
    }

    replaceChildren(...children) {
        this.childNodes = children;
    }

    setAttribute(name, value) {
        this.attributes[name] = value;
    }

    addEventListener(type, listener) {
        this.listeners[type] = listener;
    }
}

const buttons = {
    up: new FakeElement({ value: "true" }),
    down: new FakeElement({ value: "false" }),
};
const status = new FakeElement();
const counts = { up: new FakeElement(), down: new FakeElement() };
counts.up.textContent = 0;
counts.down.textContent = 0;

const bar = new FakeElement({ guideId: "5", loginUrl: "/login?next=/here" });
bar.querySelectorAll = () => Object.values(buttons);
bar.querySelector = (selector) =>
    ({
        "[data-rating-status]": status,
        ".up-count": counts.up,
        ".down-count": counts.down,
    })[selector];

const requests = [];
const waiting = [];

globalThis.document = {
    querySelectorAll: () => [bar],
    createElement: () => new FakeElement(),
};
// The script also logs errors, which are not part of the page.
console.error = () => {};
globalThis.fetch = (url, options) => {
    requests.push({ url, method: options.method, body: options.body });
    return new Promise((resolve, reject) => {
        waiting.push({ resolve, reject });
    });
};

const actions = {
    /** Presses the "up" or "down" button. */
    press(direction) {
        buttons[direction].listeners.click();
    },
    /** Answers the oldest open request, with data unless it has no JSON. */
    respond(code, data) {
        waiting.shift().resolve({
            status: code,
            ok: code >= 200 && code < 300,
            json: async () => {
                if (!data) {
                    throw new SyntaxError("Not JSON");
                }
                return data;
            },
        });
    },
    /** Lets the oldest open request fail without an answer. */
    disconnect() {
        waiting.shift().reject(new TypeError("Failed to fetch"));
    },
};

async function main() {
    const [steps, script] = process.argv.slice(2);
    require(path.resolve(script));
    for (const [name, ...args] of JSON.parse(steps)) {
        actions[name](...args);
        // Lets the promises of the script settle.
        await new Promise((resolve) => setImmediate(resolve));
    }
    const link = status.childNodes.find((node) => node.href);
    console.log(
        JSON.stringify({
            requests,
            message: status.textContent,
            link: link ? link.href : null,
            counts: [counts.up.textContent, counts.down.textContent],
            pressed: Object.keys(buttons).filter(
                (name) => buttons[name].attributes["aria-pressed"] === "true",
            ),
        }),
    );
}

main();
