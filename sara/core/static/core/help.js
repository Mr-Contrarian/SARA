// Help Mode side panel: loads the guide page named by a help icon and scrolls to the heading.
// No external requests; works offline.
(function () {
  var panel = document.getElementById("help-panel");
  var body = document.getElementById("help-panel-body");
  if (!panel) { return; }
  document.getElementById("help-panel-close").addEventListener("click", function () {
    panel.hidden = true;
  });
  document.addEventListener("click", function (event) {
    var icon = event.target.closest && event.target.closest("a.help-icon");
    if (!icon) { return; }
    event.preventDefault();
    var href = icon.getAttribute("href");
    var anchor = href.split("#")[1];
    fetch(href, { credentials: "same-origin" })
      .then(function (r) { return r.text(); })
      .then(function (text) {
        var doc = new DOMParser().parseFromString(text, "text/html");
        var article = doc.getElementById("guide-page");
        body.innerHTML = article ? article.innerHTML : "<p>Guide page not found.</p>";
        panel.hidden = false;
        var target = anchor && body.querySelector("#" + CSS.escape(anchor));
        if (target) {
          target.classList.add("guide-highlight");
          target.scrollIntoView();
        }
      });
  });
})();
