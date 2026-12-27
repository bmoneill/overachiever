/**
 * Runs profile-picture.js on a stand-in for the edit profile page.
 *
 * Usage: node profile_picture_page.js STEPS SCRIPT
 *
 * STEPS is a JSON list of what happens on the page, see `actions` below.
 * Prints the requests that were made and what the page shows then, as JSON.
 */
"use strict";

const path = require("node:path");

/** The few parts of a DOM element that the script uses. */
class FakeElement {
    constructor(tag, childNodes = []) {
        this.tag = tag;
        this.childNodes = childNodes;
        this.className = "";
        this.textContent = "";
        this.isDisabled = false;
    }

    get disabled() {
        return this.isDisabled;
    }

    /** As in browsers, what is disabled cannot keep the focus. */
    set disabled(value) {
        this.isDisabled = value;
        if (value && this.contains(document.activeElement)) {
            document.activeElement = document.body;
        }
    }

    /** Returns this element and all elements in it. */
    all() {
        return [this, ...this.childNodes.flatMap((child) => child.all())];
    }

    contains(element) {
        return this.all().includes(element);
    }

    /** Only understands a list of tags. */
    querySelector(selector) {
        const tags = selector.split(", ");
        return this.all().find((item) => tags.includes(item.tag)) || null;
    }

    append(child) {
        this.childNodes.push(child);
    }

    replaceChildren(...children) {
        this.childNodes = children;
        if (!document.body.contains(document.activeElement)) {
            document.activeElement = document.body;
        }
    }

    focus() {
        document.activeElement = this;
    }
}

/** Makes the content of the part of the page that the script replaces. */
function makePicture(name) {
    const button = new FakeElement("button");
    button.textContent = "Save picture";
    const form = new FakeElement("form", [new FakeElement("fieldset"), button]);
    form.action = "/profile-picture";
    form.name = name;
    return new FakeElement("div", [form]);
}

const picture = makePicture("old");
const status = new FakeElement("div");
const bio = new FakeElement("textarea");
const requests = [];
const waiting = [];
let choice = "";
let submit = null;

picture.addEventListener = (_type, listener) => {
    submit = listener;
};

globalThis.document = {
    body: new FakeElement("body", [bio, picture, status]),
    querySelector: (selector) =>
        ({ "[data-picture]": picture, "[data-picture-status]": status })[
            selector
        ],
    createElement: (tag) => new FakeElement(tag),
};
document.activeElement = document.body;

/** As in browsers, the fields of a disabled fieldset are left out. */
globalThis.FormData = class {
    constructor(form) {
        this.fields = form.querySelector("fieldset").disabled
            ? []
            : [["platform", choice]];
    }

    [Symbol.iterator]() {
        return this.fields[Symbol.iterator]();
    }
};

/** Reads the pages that `actions.answer` makes, which are JSON. */
globalThis.DOMParser = class {
    parseFromString(text) {
        const { name, messages } = JSON.parse(text);
        return {
            querySelector: () => name && makePicture(name),
            querySelectorAll: () =>
                messages.map(([textContent, className]) => ({
                    textContent,
                    className,
                })),
        };
    }
};

globalThis.fetch = (url, options) => {
    requests.push({ url, method: options.method, body: `${options.body}` });
    return new Promise((resolve, reject) => {
        waiting.push({ resolve, reject });
    });
};

const actions = {
    /** Selects a picture, which leaves the focus on it. */
    choose(platform) {
        choice = platform;
        picture.querySelector("fieldset").focus();
    },
    /** Presses the save button. */
    save() {
        picture.querySelector("button").focus();
        actions.pressEnter();
    },
    /** Submits the form from where the focus is. */
    pressEnter() {
        const target = picture.querySelector("form");
        submit({ target, preventDefault() {} });
    },
    /** Goes on to write the bio. */
    writeBio() {
        bio.focus();
    },
    /** Answers with a page, whose form has a name unless it has no form. */
    answer(name, messages) {
        const text = JSON.stringify({ name, messages });
        waiting.shift().resolve({ ok: true, text: async () => text });
    },
    /** Answers with an error page, which may have a message as well. */
    refuse() {
        const messages = [["From before", "flash success"]];
        const text = JSON.stringify({ name: null, messages });
        waiting.shift().resolve({ ok: false, text: async () => text });
    },
    /** Lets the request fail without an answer. */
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
    console.log(
        JSON.stringify({
            requests,
            messages: status.childNodes.map((message) => [
                message.textContent,
                message.className,
            ]),
            form: picture.querySelector("form").name,
            button: picture.querySelector("button").textContent,
            choicesDisabled: picture.querySelector("fieldset").disabled,
            focus: document.activeElement.tag,
        }),
    );
}

main();
