/**
 * Removes showcase items without leaving the page, which would discard what
 * was entered into its other forms.
 *
 * Has to be loaded after showcase-order.js.
 */
(function () {
    "use strict";

    var status = document.querySelector("[data-remove-status]");
    // The rows whose removal has not been answered yet.
    var pending = new Set();

    function announce(message, isError) {
        status.textContent = message;
        status.className = isError
            ? "flash error remove-error"
            : "visually-hidden";
    }

    /** Asks the server to remove an item, and tells if that fails. */
    function send(row, name) {
        var list = row.parentElement;

        return fetch(list.dataset.removeUrl, {
            method: "POST",
            body: new URLSearchParams({
                kind: list.dataset.reorder,
                id: row.dataset.id,
            }),
            // A redirect means that the login has expired.
            redirect: "manual",
            // Finishes even if the page is left right away.
            keepalive: true,
        })
            .then(function (response) {
                if (response.status !== 204) {
                    throw new Error("Not removed");
                }
                removeRow(row);
                announce(name + " was removed from your showcase.");
            })
            .catch(function () {
                announce("Could not remove " + name + ". Try again.", true);
            })
            .finally(function () {
                pending.delete(row);
            });
    }

    function removeRow(row) {
        var list = row.parentElement;
        var next = row.nextElementSibling || row.previousElementSibling;
        var hadFocus = row.contains(document.activeElement);

        window.showcaseOrder.drop(row);
        if (!list.children.length) {
            list.remove();
        }
        if (!document.querySelector("[data-reorder]")) {
            document.querySelector("[data-showcase-empty]").hidden = false;
        }
        // Keyboard users would otherwise start over at the top of the page.
        if (hadFocus) {
            (next || document)
                .querySelector(
                    "[data-remove-name] button, [data-showcase-empty] a",
                )
                .focus();
        }
    }

    document.addEventListener("submit", function (event) {
        var form = event.target.closest("[data-remove-name]");
        if (!form) {
            return;
        }
        event.preventDefault();
        var row = form.closest("[data-id]");
        if (pending.has(row)) {
            return;
        }
        pending.add(row);
        window.showcaseOrder.enqueue(function () {
            return send(row, form.dataset.removeName);
        });
    });
})();
