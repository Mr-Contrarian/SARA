/* Managed lists (lists.py): edit in place, add row, drag to reorder. Everything also works as plain form posts. */
(function () {
  "use strict";
  var root = document.querySelector("[data-list]");
  if (!root) return;
  var note = document.getElementById("list-note");

  function say(text) { if (note) { note.textContent = text; note.hidden = !text; } }
  function csrf() { var i = root.querySelector("input[name=csrfmiddlewaretoken]"); return i ? i.value : ""; }

  function post(data) {
    data.append("csrfmiddlewaretoken", csrf());
    return fetch(window.location.href, {
      method: "POST", body: data, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch" }
    }).then(function (r) { return r.json().then(function (b) { b.status = r.status; return b; }); });
  }

  function cellError(td, text) {
    var e = td.querySelector(".cell-error");
    if (e) e.textContent = text || "";
    var input = td.querySelector("input,select,textarea");
    if (input) input.setAttribute("aria-invalid", text ? "true" : "false");
  }

  // Edit in place: save a cell when it changes.
  root.addEventListener("change", function (ev) {
    var el = ev.target, tr = el.closest("tr[data-pk]"), td = el.closest("td");
    if (!tr || !td || !td.dataset.col || !el.name) return;
    var data = new FormData();
    data.append("_action", "cell"); data.append("pk", tr.dataset.pk); data.append("field", td.dataset.col);
    if (tr.dataset.kind) data.append("kind", tr.dataset.kind);
    if (el.multiple) {
      Array.prototype.forEach.call(el.selectedOptions, function (o) { data.append(el.name, o.value); });
    } else if (el.type === "checkbox") {
      if (el.checked) data.append(el.name, "on");
    } else {
      data.append(el.name, el.value);
    }
    post(data).then(function (b) {
      if (b.ok) { cellError(td, ""); say("Saved."); }
      else {
        var all = [];
        Object.keys(b.errors || {}).forEach(function (k) { all = all.concat(b.errors[k]); });
        cellError(td, (all.length ? all : ["Not saved."]).join(" ")); say("");
      }
    }).catch(function () { cellError(td, "Not saved: no connection."); });
  });

  // Enter in a cell saves it (change fires on blur) without submitting anything else.
  root.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && ev.target.matches("tr[data-pk] input:not([type=checkbox])")) {
      ev.preventDefault(); ev.target.blur();
    }
  });

  // Confirm before delete.
  root.addEventListener("submit", function (ev) {
    var msg = ev.target.dataset && ev.target.dataset.confirm;
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  // Tree: collapse and drag among siblings only (a group moves with everything under it).
  var tree = root.querySelector("table[data-tree]");
  if (tree) {
    var tb = tree.tBodies[0], from = null;
    tb.addEventListener("click", function (ev) {
      var t = ev.target.closest(".tree-toggle");
      if (!t) return;
      var tr = t.closest("tr"), open = t.getAttribute("aria-expanded") !== "true";
      t.setAttribute("aria-expanded", open ? "true" : "false");
      t.innerHTML = open ? "&#9662;" : "&#9656;";
      var collapsed = {};
      Array.prototype.forEach.call(tb.querySelectorAll(".tree-toggle[aria-expanded=false]"), function (b) {
        collapsed[b.closest("tr").dataset.pk] = true;
      });
      Array.prototype.forEach.call(tb.querySelectorAll("tr[data-anc]"), function (r) {
        if (r === tr || r.dataset.anc.indexOf("," + tr.dataset.pk + ",") === -1) return;
        var hide = !open;
        if (open) {  // a group still collapsed below keeps its own contents hidden
          r.dataset.anc.split(",").forEach(function (a) { if (a && a !== tr.dataset.pk && collapsed[a] && a !== r.dataset.pk) hide = true; });
        }
        r.hidden = hide;
      });
    });
    tb.addEventListener("dragstart", function (ev) {
      var h = ev.target.closest(".drag-handle");
      if (!h) { ev.preventDefault(); return; }
      from = h.closest("tr"); ev.dataTransfer.setData("text/plain", from.dataset.pk);
    });
    tb.addEventListener("dragover", function (ev) {
      var over = ev.target.closest("tr[data-kind=group]");
      if (from && over && over !== from && over.dataset.parent === from.dataset.parent) ev.preventDefault();
    });
    tb.addEventListener("drop", function (ev) {
      var over = ev.target.closest("tr[data-kind=group]");
      if (!from || !over || over === from || over.dataset.parent !== from.dataset.parent) { from = null; return; }
      ev.preventDefault();
      var sibs = Array.prototype.filter.call(tb.querySelectorAll("tr[data-kind=group]"), function (r) { return r.dataset.parent === from.dataset.parent; });
      var ids = sibs.map(function (r) { return r.dataset.pk; });
      ids.splice(ids.indexOf(from.dataset.pk), 1);
      ids.splice(ids.indexOf(over.dataset.pk) + (sibs.indexOf(from) < sibs.indexOf(over) ? 1 : 0), 0, from.dataset.pk);
      var data = new FormData();
      data.append("_action", "reorder"); data.append("parent", from.dataset.parent); data.append("ids", ids.join(","));
      from = null;
      post(data).then(function (b) { if (b.ok) window.location.reload(); else say(b.message || "Order not saved."); });
    });
    return;
  }

  // Drag to reorder.
  var table = root.querySelector("table[data-ordered]");
  if (!table) return;
  var tbody = table.tBodies[0], dragging = null;
  tbody.addEventListener("dragstart", function (ev) {
    var h = ev.target.closest(".drag-handle");
    if (!h) { ev.preventDefault(); return; }
    dragging = h.closest("tr"); dragging.classList.add("dragging");
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", dragging.dataset.pk);
  });
  tbody.addEventListener("dragover", function (ev) {
    if (!dragging) return;
    ev.preventDefault();
    var over = ev.target.closest("tr[data-pk]");
    if (!over || over === dragging) return;
    var after = ev.clientY > over.getBoundingClientRect().top + over.offsetHeight / 2;
    tbody.insertBefore(dragging, after ? over.nextSibling : over);
  });
  tbody.addEventListener("dragend", function () {
    if (!dragging) return;
    dragging.classList.remove("dragging"); dragging = null;
    var ids = Array.prototype.map.call(tbody.querySelectorAll("tr[data-pk]"), function (r) { return r.dataset.pk; });
    var data = new FormData();
    data.append("_action", "reorder"); data.append("ids", ids.join(","));
    post(data).then(function (b) {
      if (b.ok) say("Order saved."); else { say(b.message || "Order not saved."); window.location.reload(); }
    });
  });
})();
