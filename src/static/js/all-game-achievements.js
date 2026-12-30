/**
 * Search, sorting and pages of the achievements of a game.
 *
 * Has to be loaded after pagination.js.
 */
OAPagination({
    containerId: "achievements-container",
    cardSelector: ".achievement",
    pageSize: 50,
    searchInputId: "achievement-search",
    searchAttrs: ["data-name", "data-desc"],
    sortSelectId: "achievement-sort",
    sortModes: {
        az: { attr: "data-name", dir: "asc" },
        gamerscore: {
            attr: "data-gamerscore",
            type: "number",
            dir: "desc",
        },
        rarity: {
            attr: "data-rarity",
            type: "number",
            dir: "asc",
            defaultVal: 100,
        },
    },
    noResultsId: "no-results",
    countId: "achievement-count",
    countSuffix: "achievement",
});
