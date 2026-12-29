/**
 * Runs confirm.js on a stand-in for a page.
 *
 * Usage: node confirm_page.js STEPS SCRIPT
 *
 * STEPS is a JSON list of [question, answer] pairs, one for each form that is
 * submitted. Prints the questions that were asked, and which forms were sent.
 */
"use strict";

const path = require("node:path");

const asked = [];
let answer = null;
let submit = null;
global.document = {
    addEventListener(_type, listener) {
        submit = listener;
    },
};
global.window = {
    confirm(question) {
        asked.push(question);
        return answer;
    },
};
require(path.resolve(process.argv[3]));

const sent = JSON.parse(process.argv[2]).map(([question, reply]) => {
    let isSent = true;
    answer = reply;
    submit({
        submitter: { getAttribute: () => question },
        preventDefault() {
            isSent = false;
        },
    });
    return isSent;
});
console.log(JSON.stringify({ asked, sent }));
