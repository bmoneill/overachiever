/** Copies post text, which Facebook does not let a link fill in. */
(function () {
    "use strict";

    if (!navigator.clipboard) {
        return;
    }

    document.querySelectorAll("[data-copy]").forEach(function (button) {
        button.hidden = false;
    });

    document.addEventListener("click", function (event) {
        var button = event.target.closest("[data-copy]");
        if (!button) {
            return;
        }

        function report(message) {
            button.textContent = message;
            setTimeout(function () {
                button.textContent = "Copy text";
            }, 2000);
        }

        navigator.clipboard.writeText(button.getAttribute("data-copy")).then(
            function () {
                report("Copied");
            },
            function () {
                report("Could not copy");
            },
        );
    });
})();
