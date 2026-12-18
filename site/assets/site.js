// Mod list filter: text search (title, summary, game, tags) and platform. Without JS every mod shows.
(function () {
  var search = document.getElementById("search");
  var platform = document.getElementById("platform");
  if (!search || !platform) return;
  var cards = Array.prototype.slice.call(document.querySelectorAll(".card[data-text]"));
  var games = Array.prototype.slice.call(document.querySelectorAll(".game"));
  var empty = document.getElementById("empty");

  function apply() {
    var words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    var wanted = platform.value;
    cards.forEach(function (card) {
      var text = card.getAttribute("data-text");
      var match = words.every(function (w) { return text.indexOf(w) !== -1; });
      if (wanted) match = match && card.getAttribute("data-" + wanted) === "tested";
      card.hidden = !match;
    });
    var shown = 0;
    games.forEach(function (game) {
      var visible = game.querySelectorAll(".card:not([hidden])").length;
      game.hidden = visible === 0;
      shown += visible;
    });
    if (empty) empty.hidden = shown !== 0;
  }

  search.addEventListener("input", apply);
  platform.addEventListener("change", apply);
  apply();
})();
