/** Opens and closes the site menu on small screens. */
(function () {
    "use strict";

    var toggle = document.getElementById("nav-toggle");
    if (!toggle) {
        return;
    }

    function setOpen(open) {
        toggle.setAttribute("aria-expanded", String(open));
    }

    toggle.addEventListener("click", function () {
        setOpen(toggle.getAttribute("aria-expanded") !== "true");
    });

    document.addEventListener("keydown", function (event) {
        if (
            event.key === "Escape" &&
            toggle.getAttribute("aria-expanded") === "true"
        ) {
            setOpen(false);
            toggle.focus();
        }
    });
})();
