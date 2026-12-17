// Theme toggle, persisted across visits.
(function () {
  var toggle = document.getElementById("theme-toggle");
  function label() {
    toggle.textContent = document.documentElement.dataset.theme === "dark" ? "Light" : "Dark";
  }
  if (toggle) {
    label();
    toggle.addEventListener("click", function () {
      var next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("ic-theme", next);
      label();
    });
  }
})();

// Practice page: elapsed timer and live word count.
(function () {
  var timer = document.getElementById("timer");
  var answer = document.getElementById("answer");
  if (!timer || !answer) return;
  var secondsField = document.getElementById("seconds");
  var wordCount = document.getElementById("word-count");
  var started = Date.now();
  setInterval(function () {
    var elapsed = Math.floor((Date.now() - started) / 1000);
    secondsField.value = elapsed;
    timer.textContent = Math.floor(elapsed / 60) + ":" + String(elapsed % 60).padStart(2, "0");
  }, 500);
  answer.addEventListener("input", function () {
    var words = answer.value.trim().split(/\s+/).filter(Boolean);
    wordCount.textContent = answer.value.trim() ? words.length : 0;
  });
})();
