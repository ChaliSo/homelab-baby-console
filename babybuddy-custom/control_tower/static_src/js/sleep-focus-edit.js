(function () {
  "use strict";
  var focus = document.querySelector("[data-sleep-focus]");
  var dialog = document.querySelector("[data-sleep-start-dialog]");
  if (!focus || !dialog) return;
  var trigger = document.querySelector("[data-sleep-start-edit]");
  var form = dialog.querySelector("[data-sleep-start-form]");
  var input = dialog.querySelector("[data-sleep-start-input]");
  var error = dialog.querySelector("[data-sleep-start-error]");
  var label = document.querySelector("[data-sleep-start-label]");
  var slug = document.getElementById("dashboard-control-tower").dataset
    .childSlug;
  function csrf() {
    var field = document.querySelector(
      "#control-tower-csrf input[name=csrfmiddlewaretoken]",
    );
    return field ? field.value : "";
  }
  trigger.addEventListener("click", function () {
    error.hidden = true;
    dialog.showModal();
  });
  dialog
    .querySelector("[data-sleep-start-close]")
    .addEventListener("click", function () {
      dialog.close();
    });
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    error.hidden = true;
    fetch(
      "/children/" + encodeURIComponent(slug) + "/control/sleep/start-time/",
      {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify({ started_at: input.value }),
      },
    )
      .then(function (response) {
        return response.json().then(function (data) {
          if (!response.ok) throw new Error(data.detail || "无法更新开始时间");
          return data;
        });
      })
      .then(function (data) {
        focus.dataset.startedAt = data.started_at;
        input.value = data.started_input;
        label.textContent = data.started_label;
        dialog.close();
      })
      .catch(function (err) {
        error.textContent = err.message;
        error.hidden = false;
      });
  });
})();
