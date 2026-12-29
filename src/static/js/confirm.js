/** Asks before a button with a data-confirm question submits its form. */
(function () {
    "use strict";

    document.addEventListener("submit", function (event) {
        var question =
            event.submitter && event.submitter.getAttribute("data-confirm");
        if (question && !window.confirm(question)) {
            event.preventDefault();
        }
    });
})();
