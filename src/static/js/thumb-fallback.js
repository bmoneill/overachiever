/**
 * Shows the first letter of the name in place of covers, icons and avatars that
 * fail to load. Platforms do not have an image for every game, and new ones are
 * still being downloaded when they are first shown.
 */
(function () {
    "use strict";

    /** Replaces an image by what the page contains if there is none. */
    function showLetter(image) {
        var letter = document.createElement("span");
        letter.className = image.className;
        letter.setAttribute("aria-hidden", "true");
        letter.textContent = image.dataset.letter;
        image.replaceWith(letter);
    }

    // This event does not bubble, but can be caught on its way to the image.
    document.addEventListener(
        "error",
        function (event) {
            if (event.target.matches("img[data-letter]")) {
                showLetter(event.target);
            }
        },
        true,
    );

    // These failed before the script was loaded.
    document.querySelectorAll("img[data-letter]").forEach(function (image) {
        if (image.complete && !image.naturalWidth) {
            showLetter(image);
        }
    });
})();
