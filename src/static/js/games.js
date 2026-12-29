/**
 * Search, sorting and pages of the list of a player's games.
 *
 * Has to be loaded after pagination.js.
 */
OAPagination({
    containerId: "games-grid",
    cardSelector: ".game-card",
    pageSize: 50,
    searchInputId: "game-search",
    searchAttrs: ["data-name"],
    sortSelectId: "game-sort",
    sortModes: {
        az: { attr: "data-name", dir: "asc" },
        "last-played": { attr: "data-last-played", dir: "desc" },
        achievements: {
            attr: "data-achievements",
            type: "number",
            dir: "desc",
        },
    },
    platformFilterId: "platform-filter",
    platformAttr: "data-platform",
    hiddenClass: "hidden",
    noResultsId: "no-results",
});
