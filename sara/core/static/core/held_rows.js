/* Outstanding from import: "tick all shown". Without this script every row is ticked by hand. */
(function () {
  "use strict";
  var all = document.querySelector("[data-tick-all]");
  if (!all) return;
  all.addEventListener("change", function () {
    document.querySelectorAll("#held-rows input[name=rows]").forEach(function (box) { box.checked = all.checked; });
  });
})();
