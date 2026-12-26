// Shell behaviour: rail flyouts and clickable list rows. Without this script every link still works.
(function () {
  var rail = document.querySelector(".shell-rail");
  var flyouts = document.querySelectorAll(".shell-flyout");

  function closeAll() {
    flyouts.forEach(function (f) { f.hidden = true; });
  }

  if (rail) {
    rail.addEventListener("click", function (event) {
      var link = event.target.closest("a[data-section]");
      if (!link) { return; }
      var key = link.getAttribute("data-section");
      var flyout = document.querySelector('.shell-flyout[data-section="' + key + '"]');
      if (!flyout) { return; }
      event.preventDefault();
      var wasOpen = !flyout.hidden;
      closeAll();
      flyout.hidden = wasOpen;
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") { closeAll(); }
  });

  document.addEventListener("click", function (event) {
    if (event.target.closest(".shell-flyout") || event.target.closest(".shell-rail")) { return; }
    closeAll();
  });

  document.addEventListener("click", function (event) {
    var row = event.target.closest("table.grid tr[data-href]");
    if (!row || event.target.closest("a, button, input, select, label")) { return; }
    window.location.href = row.getAttribute("data-href");
  });
})();
