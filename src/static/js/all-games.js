/**
 * Search, sorting and pages of the list of all games.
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
