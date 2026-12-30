/**
 * Guide rating: wires up the thumbs-up / thumbs-down buttons.
 *
 * Sends a POST to /api/guides/<id>/rate with {"rating": true/false}, then
 * updates the counts and the active state in place.  If that fails, a message
 * next to the buttons says so.
 */
document.querySelectorAll(".guide-rating-bar").forEach((bar) => {
    const buttons = bar.querySelectorAll(".rating-btn");
    const status = bar.querySelector("[data-rating-status]");

    /** Mark the button matching the user's vote (true, false or null). */
    function showVote(vote) {
        buttons.forEach((button) => {
            const isUp = button.dataset.value === "true";
            const active = vote === isUp;
            button.classList.toggle("active-up", active && isUp);
            button.classList.toggle("active-down", active && !isUp);
            button.setAttribute("aria-pressed", String(active));
        });
    }

    /** Ask the user to log in, which leads back to this page. */
    function showLogin() {
        const link = document.createElement("a");
        link.href = bar.dataset.loginUrl;
        link.textContent = "Log in";
        status.replaceChildren("Your login has expired. ", link);
    }

    buttons.forEach((button) => {
        button.addEventListener("click", async () => {
            // Also makes screen readers announce the same message again.
            status.replaceChildren();
            try {
                const response = await fetch(
                    `/api/guides/${bar.dataset.guideId}/rate`,
                    {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            rating: button.dataset.value === "true",
                        }),
                    },
                );
                if (response.status === 401) {
                    showLogin();
                    return;
                }
                if (!response.ok) {
                    throw new Error(`Status ${response.status}`);
                }
                const data = await response.json();

                bar.querySelector(".up-count").textContent = data.up;
                bar.querySelector(".down-count").textContent = data.down;
                showVote(data.user_vote);
            } catch (error) {
                console.error("Rating failed:", error);
                status.replaceChildren(
                    "Could not save your rating. Try again.",
                );
            }
        });
    });
});
