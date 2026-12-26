/**
 * Guide rating: wires up the thumbs-up / thumbs-down buttons.
 *
 * Sends a POST to /api/guides/<id>/rate with {"rating": true/false}, then
 * updates the counts and the active state in place.
 */
document.querySelectorAll(".guide-rating-bar").forEach((bar) => {
    const buttons = bar.querySelectorAll(".rating-btn");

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

    buttons.forEach((button) => {
        button.addEventListener("click", async () => {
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
                if (!response.ok) return;
                const data = await response.json();

                bar.querySelector(".up-count").textContent = data.up;
                bar.querySelector(".down-count").textContent = data.down;
                showVote(data.user_vote);
            } catch (error) {
                console.error("Rating failed:", error);
            }
        });
    });
});
