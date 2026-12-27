/**
 * Reorders showcase items by dragging their handles with a mouse, finger or
 * pen, or with the arrow keys.
 */
(function () {
    "use strict";

    // How close to the edge of the window a drag starts to scroll the page.
    var SCROLL_EDGE = 60;
    var SCROLL_STEP = 8;

    var status = document.querySelector("[data-reorder-status]");
    var sending = false;
    // The newest order of each list that still has to be sent.
    var unsaved = new Map();
    var drag = null;

    function rows(list) {
        return Array.from(list.children);
    }

    function ids(list) {
        return rows(list).map(function (row) {
            return row.dataset.id;
        });
    }

    function announce(message, isError) {
        status.textContent = message;
        status.className = isError
            ? "flash error reorder-error"
            : "visually-hidden";
    }

    /** Sends an order of a list to the server, and tells if that fails. */
    function send(list, order) {
        var body = new URLSearchParams({ kind: list.dataset.reorder });
        order.forEach(function (id) {
            body.append("order", id);
        });

        return fetch(list.dataset.url, {
            method: "POST",
            body: body,
            // A redirect means that the login has expired.
            redirect: "manual",
            // Finishes even if the page is left right away.
            keepalive: true,
        })
            .then(function (response) {
                if (response.status !== 204) {
                    throw new Error("Not saved");
                }
                if (status.classList.contains("error")) {
                    announce("New order saved.");
                }
            })
            .catch(function () {
                announce(
                    "Could not save the new order. Reload the page and try again.",
                    true,
                );
            });
    }

    /** Sends the next unsaved order, unless a request is still running. */
    function sendNext() {
        if (sending || !unsaved.size) {
            return;
        }
        var list = unsaved.keys().next().value;
        var order = unsaved.get(list);
        unsaved.delete(list);
        sending = true;
        send(list, order).then(function () {
            sending = false;
            sendNext();
        });
    }

    /**
     * Stores the order of a list. Requests are sent one after the other, so
     * that an older order cannot replace a newer one. Of the orders made in
     * the meantime, only the newest is sent.
     */
    function save(list) {
        // Read now, since another drag may be under way when this is sent.
        unsaved.set(list, ids(list));
        sendNext();
    }

    function announcePosition(list, row) {
        announce(
            "Moved to position " +
                (rows(list).indexOf(row) + 1) +
                " of " +
                list.children.length +
                ".",
        );
    }

    function middle(element) {
        var box = element.getBoundingClientRect();
        return box.top + box.height / 2;
    }

    /**
     * Keeps the dragged row under the pointer. The other rows are moved around
     * it, since moving the row itself would interrupt the touch.
     */
    function follow() {
        var row = drag.row;
        var list = drag.list;
        row.style.transform = "";
        var centre =
            drag.y - drag.grab + row.getBoundingClientRect().height / 2;

        while (
            row.previousElementSibling &&
            centre < middle(row.previousElementSibling)
        ) {
            list.insertBefore(row.previousElementSibling, row.nextSibling);
        }
        while (
            row.nextElementSibling &&
            centre > middle(row.nextElementSibling)
        ) {
            list.insertBefore(row.nextElementSibling, row);
        }

        var offset = drag.y - drag.grab - row.getBoundingClientRect().top;
        row.style.transform = "translateY(" + offset + "px)";
    }

    function autoScroll() {
        var step = 0;
        if (drag.y < SCROLL_EDGE) {
            step = -SCROLL_STEP;
        } else if (drag.y > window.innerHeight - SCROLL_EDGE) {
            step = SCROLL_STEP;
        }
        // Only scroll once the pointer has moved, not on a mere press.
        if (step && drag.moved) {
            window.scrollBy(0, step);
            follow();
        }
        drag.frame = requestAnimationFrame(autoScroll);
    }

    function finish(cancelled) {
        var list = drag.list;
        var row = drag.row;
        var before = drag.before;
        cancelAnimationFrame(drag.frame);
        row.style.transform = "";
        row.classList.remove("dragging");
        list.classList.remove("reordering");
        drag = null;

        if (cancelled) {
            before.forEach(function (item) {
                list.appendChild(item);
            });
        } else if (
            rows(list).some(function (item, index) {
                return item !== before[index];
            })
        ) {
            announcePosition(list, row);
            save(list);
        }
    }

    document.addEventListener("pointerdown", function (event) {
        var handle = event.target.closest("[data-drag-handle]");
        if (!handle || drag || event.button !== 0) {
            return;
        }
        // Keeps the browser from selecting text while dragging.
        event.preventDefault();
        var row = handle.closest("[data-id]");
        var list = row.parentElement;
        drag = {
            pointer: event.pointerId,
            list: list,
            row: row,
            before: rows(list),
            y: event.clientY,
            grab: event.clientY - row.getBoundingClientRect().top,
            moved: false,
        };
        row.classList.add("dragging");
        list.classList.add("reordering");
        drag.frame = requestAnimationFrame(autoScroll);
    });

    document.addEventListener("pointermove", function (event) {
        if (drag && event.pointerId === drag.pointer) {
            drag.y = event.clientY;
            drag.moved = true;
            follow();
        }
    });

    document.addEventListener("pointerup", function (event) {
        if (drag && event.pointerId === drag.pointer) {
            finish(false);
        }
    });

    document.addEventListener("pointercancel", function (event) {
        if (drag && event.pointerId === drag.pointer) {
            finish(true);
        }
    });

    document.addEventListener("keydown", function (event) {
        if (drag) {
            if (event.key === "Escape") {
                finish(true);
            }
            return;
        }
        var handle = event.target.closest("[data-drag-handle]");
        if (!handle) {
            return;
        }
        var row = handle.closest("[data-id]");
        var list = row.parentElement;
        // The neighbour is moved, so that the handle keeps the focus.
        if (event.key === "ArrowUp") {
            event.preventDefault();
            if (!row.previousElementSibling) {
                return;
            }
            list.insertBefore(row.previousElementSibling, row.nextSibling);
        } else if (event.key === "ArrowDown") {
            event.preventDefault();
            if (!row.nextElementSibling) {
                return;
            }
            list.insertBefore(row.nextElementSibling, row);
        } else {
            return;
        }
        announcePosition(list, row);
        save(list);
    });

    // Nothing can be sent later, so this does not wait for its turn.
    window.addEventListener("pagehide", function () {
        unsaved.forEach(function (order, list) {
            send(list, order);
        });
        unsaved.clear();
    });

    document.querySelectorAll("[data-drag-handle]").forEach(function (handle) {
        handle.hidden = false;
    });
})();
