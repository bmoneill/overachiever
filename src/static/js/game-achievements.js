/**
 * Search, sorting and pages of a player's achievements in a game.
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
        "date-unlocked": function (a, b) {
            var ua = parseInt(a.getAttribute("data-unlocked"), 10);
            var ub = parseInt(b.getAttribute("data-unlocked"), 10);
            if (ua !== ub) return ub - ua;
            if (ua === 1) {
                var da = a.getAttribute("data-date") || "";
                var db = b.getAttribute("data-date") || "";
                if (da && db) return db.localeCompare(da);
                if (da) return -1;
                if (db) return 1;
                return 0;
            }
            var na = a.getAttribute("data-name") || "";
            var nb = b.getAttribute("data-name") || "";
            return na.localeCompare(nb);
        },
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
    sections: {
        attr: "data-unlocked",
        groupSortMode: "date-unlocked",
        order: ["1", "0"],
        headers: {
            "1": {
                headerId: "unlocked-header",
                countId: "unlocked-count",
            },
            "0": {
                headerId: "locked-header",
                countId: "locked-count",
            },
        },
    },
});
