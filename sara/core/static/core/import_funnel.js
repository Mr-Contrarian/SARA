/* Import screens funnel the user (stage 4a12 C). Without this script every input of a row shows, as before.
   With it, a row shows only what its chosen action needs. Hooks: [data-funnel] row cell, [data-funnel-action] the
   action select, [data-show-for="a b"] parts shown for those actions, [data-group-sub] + [data-group-select] the
   subsystem-then-group pair of Create class, [data-alias-toggle] + [data-alias-box] the manufacturer alias pair,
   [data-apply-table] the Apply to all box. */
(function () {
  "use strict";

  function sync(cell) {
    var action = cell.querySelector("[data-funnel-action]");
    var value = action ? action.value : "";
    cell.querySelectorAll("[data-show-for]").forEach(function (part) {
      part.hidden = part.dataset.showFor.split(" ").indexOf(value) < 0;
    });
  }

  document.querySelectorAll("[data-funnel]").forEach(function (cell) {
    var action = cell.querySelector("[data-funnel-action]");
    if (action) {
      action.addEventListener("change", function () { sync(cell); });
      sync(cell);
    }
    var tick = cell.querySelector("[data-alias-toggle]");
    var box = cell.querySelector("[data-alias-box]");
    if (tick && box) {
      var showBox = function () { box.hidden = !tick.checked; };
      tick.addEventListener("change", showBox);
      showBox();
    }
    var sub = cell.querySelector("[data-group-sub]");
    var group = cell.querySelector("[data-group-select]");
    if (sub && group) {
      var all = Array.prototype.slice.call(group.options);
      var fill = function () {
        var keep = all.filter(function (o) { return !sub.value || o.dataset.root === sub.value; });
        while (group.options.length) group.remove(0);
        keep.forEach(function (o) { group.appendChild(o); });
        group.hidden = keep.length === 1;  // never a one-option box: the one group is simply taken
        if (keep.length) group.value = keep[0].value;
      };
      sub.addEventListener("change", fill);
      fill();
    }
  });

  document.querySelectorAll("[data-apply-table]").forEach(function (box) {
    box.querySelector("button").addEventListener("click", function () {
      var value = box.querySelector("select").value;
      if (!value) return;
      document.querySelectorAll("#" + box.dataset.applyTable + " select[name$=_action]").forEach(function (row) {
        if (Array.prototype.some.call(row.options, function (o) { return o.value === value; })) {
          row.value = value;
          row.dispatchEvent(new Event("change"));
        }
      });
    });
  });
})();
