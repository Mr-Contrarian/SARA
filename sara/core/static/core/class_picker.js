/* Linked subsystem and class dropdowns (stage 4a11 B1). Without this script the "Show classes" button posts the
   chosen subsystem and the server fills the second list. */
(function () {
  "use strict";
  var source = document.getElementById("class-map");
  if (!source) return;
  var map = JSON.parse(source.textContent);

  document.querySelectorAll(".class-picker").forEach(function (box) {
    var sub = box.querySelector("[data-picker-sub]");
    var cls = box.querySelector("[data-picker-class]");
    var button = box.querySelector("[data-picker-button]");
    if (!sub || !cls) return;
    if (button) button.hidden = true;
    sub.addEventListener("change", function () {
      while (cls.options.length > 1) cls.remove(1);
      (map[sub.value] || []).forEach(function (row) {
        var o = document.createElement("option");
        o.value = row[0];
        o.textContent = row[1];
        cls.appendChild(o);
      });
      cls.value = "";
    });
  });
})();
