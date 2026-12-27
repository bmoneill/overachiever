/**
 * Saves the profile picture without leaving the page, which would discard what
 * was entered into its other forms.
 *
 * The server answers with the page that would have been shown otherwise. Its
 * messages, and its form with the current pictures, are taken over from there.
 */
(function () {
    "use strict";

    var picture = document.querySelector("[data-picture]");
    var status = document.querySelector("[data-picture-status]");
    var saving = false;

    function show(message, classes) {
        var element = document.createElement("div");
        element.className = classes;
        element.textContent = message;
        status.append(element);
    }

    /** Takes over the picture form and the messages from another page. */
    function update(html) {
        var page = new DOMParser().parseFromString(html, "text/html");
        // Missing on the login page, which says why it is shown.
        var current = page.querySelector("[data-picture]");
        var messages = page.querySelectorAll(".flash");
        if (!messages.length) {
            throw new Error("Unexpected page");
        }

        if (current) {
            var hadFocus = picture.contains(document.activeElement);
            picture.replaceChildren.apply(
                picture,
                Array.from(current.childNodes),
            );
            // Keyboard users would otherwise start over at the top of the page.
            if (hadFocus) {
                picture.querySelector("button, a").focus();
            }
        }
        messages.forEach(function (message) {
            show(message.textContent, message.className);
        });
    }

    picture.addEventListener("submit", function (event) {
        event.preventDefault();
        if (saving) {
            return;
        }
        saving = true;

        var form = event.target;
        var choices = form.querySelector("fieldset");
        var button = form.querySelector("button");
        var label = button.textContent;
        var body = new URLSearchParams(new FormData(form));

        // The picture may have to be retrieved first, which takes a while. A
        // choice made in the meantime would be lost.
        if (choices.contains(document.activeElement)) {
            button.focus();
        }
        choices.disabled = true;
        button.textContent = "Saving…";
        status.replaceChildren();

        fetch(form.action, { method: "POST", body: body })
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Not saved");
                }
                return response.text();
            })
            .then(update)
            .catch(function () {
                show("Could not save your picture. Try again.", "flash error");
            })
            .finally(function () {
                // The form is still there if it was not replaced.
                choices.disabled = false;
                button.textContent = label;
                saving = false;
            });
    });
})();
