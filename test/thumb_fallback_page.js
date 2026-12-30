/**
 * Runs thumb-fallback.js on a stand-in for a page with images.
 *
 * Usage: node thumb_fallback_page.js STEPS SCRIPT
 *
 * STEPS is a JSON list of what happens on the page, see `actions` below.
 * Prints what the page shows then, as JSON.
 */
"use strict";

const path = require("node:path");

/** The few parts of a DOM element that the script uses. */
class FakeElement {
    constructor(tag) {
        this.tag = tag;
        this.className = "";
        this.textContent = "";
        this.dataset = {};
        this.attributes = {};
    }

    setAttribute(name, value) {
        this.attributes[name] = value;
    }

    /** Only understands the selector of the script. */
    matches(selector) {
        if (selector !== "img[data-letter]") {
            throw new Error(`Unexpected selector: ${selector}`);
        }
        return this.tag === "img" && "letter" in this.dataset;
    }

    replaceWith(element) {
        const index = elements.indexOf(this);
        if (index !== -1) {
            elements[index] = element;
        }
    }
}

const elements = [];
const listeners = [];

global.document = {
    createElement: (tag) => new FakeElement(tag),
    querySelectorAll: (selector) =>
        elements.filter((element) => element.matches(selector)),
    addEventListener(type, listener, capture) {
        // Without `capture`, the script would not learn of these errors.
        if (type === "error" && capture) {
            listeners.push(listener);
        }
    },
};

const actions = {
    /** Adds an image, which is "loading", "loaded" or "failed". */
    add(letter, state) {
        const image = new FakeElement("img");
        image.className = "thumb avatar";
        if (letter !== null) {
            image.dataset.letter = letter;
        }
        image.complete = state !== "loading";
        image.naturalWidth = state === "loaded" ? 128 : 0;
        elements.push(image);
    },
    /** Loads the script. */
    load() {
        require(path.resolve(process.argv[3]));
    },
    /** Lets an image fail. */
    fail(index) {
        listeners.forEach((listener) => listener({ target: elements[index] }));
    },
};

for (const [name, ...args] of JSON.parse(process.argv[2])) {
    actions[name](...args);
}
console.log(
    JSON.stringify({
        shown: elements.map(({ tag, className, textContent, attributes }) => [
            tag,
            className,
            textContent,
            attributes["aria-hidden"] || null,
        ]),
    }),
);
