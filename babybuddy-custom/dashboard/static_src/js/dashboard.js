/* Baby Buddy Dashboard
 *
 * Provides a "watch" function to update the dashboard at one minute intervals
 * and/or on visibility state changes.
 */
BabyBuddy.Dashboard = (function ($) {
  var runIntervalId = null;
  var dashboardElement = null;
  var hidden = null;

  var Dashboard = {
    watch: function (element_id, refresh_rate) {
      dashboardElement = $("#" + element_id);

      if (dashboardElement.length == 0) {
        console.error("Baby Buddy: Dashboard element not found.");
        return false;
      }

      if (typeof document.hidden !== "undefined") {
        hidden = "hidden";
      } else if (typeof document.msHidden !== "undefined") {
        hidden = "msHidden";
      } else if (typeof document.webkitHidden !== "undefined") {
        hidden = "webkitHidden";
      }

      if (
        typeof window.addEventListener === "undefined" ||
        typeof document.hidden === "undefined"
      ) {
        if (refresh_rate) {
          runIntervalId = setInterval(this.update, refresh_rate);
        }
      } else {
        window.addEventListener(
          "focus",
          Dashboard.handleVisibilityChange,
          false,
        );
        if (refresh_rate) {
          runIntervalId = setInterval(
            Dashboard.handleVisibilityChange,
            refresh_rate,
          );
        }
      }
    },

    handleVisibilityChange: function () {
      if (!document[hidden]) {
        Dashboard.update();
      }
    },

    update: function () {
      // TODO: Someday maybe update in place?
      location.reload();
    },
  };

  return Dashboard;
})(jQuery);

(function dashboardWidgets() {
  window.addEventListener("load", function () {
    var grid = document.querySelector(".care-card-grid");
    var edit = document.querySelector("[data-dashboard-edit]");
    var addOpen = document.querySelector("[data-dashboard-add-open]");
    var form = document.getElementById("dashboard-card-config-form");
    var library = document.querySelector(".care-card-library");
    if (!grid || !edit || !form || !library) return;
    var cards = JSON.parse(
      form.querySelector("input[name=cards]").value || "[]",
    );
    var metrics = {
      feeding_count: "喂养次数",
      feeding_amount: "奶量",
      sleep_duration: "睡眠",
      diaper_count: "尿布",
      last_feeding: "最近喂养",
      last_sleep: "最近睡眠",
      last_diaper: "最近尿布",
    };
    var periods = { day: "今天", week: "近 7 天", month: "近 30 天" };
    function options(select, values, selected) {
      select.innerHTML = Object.keys(values)
        .map(function (key) {
          return (
            '<option value="' +
            key +
            '"' +
            (key === selected ? " selected" : "") +
            ">" +
            values[key] +
            "</option>"
          );
        })
        .join("");
    }
    function save() {
      form.querySelector("input[name=cards]").value = JSON.stringify(cards);
      var body = new URLSearchParams(new FormData(form));
      fetch(form.action, {
        method: "POST",
        headers: {
          "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value,
        },
        body: body,
      })
        .then(function (response) {
          if (!response.ok) throw new Error("Could not save dashboard cards");
          window.location.reload();
        })
        .catch(function () {
          window.alert("无法保存看板卡片，请重试。");
        });
    }
    function wire(slot) {
      var card = cards.find(function (item) {
        return item.id === slot.dataset.cardId;
      });
      if (!card) return;
      var metric = slot.querySelector("[data-card-metric-select]");
      var period = slot.querySelector("[data-card-period-select]");
      options(metric, metrics, card.metric);
      options(period, periods, card.period);
      metric.onchange = function () {
        card.metric = metric.value;
        save();
      };
      period.onchange = function () {
        card.period = period.value;
        save();
      };
      slot.querySelector("[data-card-size]").onclick = function () {
        card.size = card.size === "wide" ? "normal" : "wide";
        save();
      };
      slot.querySelector("[data-card-remove]").onclick = function () {
        cards = cards.filter(function (item) {
          return item.id !== card.id;
        });
        save();
      };
    }
    grid.querySelectorAll(".care-card-slot").forEach(wire);
    var addMetric = library.querySelector("[data-card-add-metric]");
    var addPeriod = library.querySelector("[data-card-add-period]");
    options(addMetric, metrics, "feeding_count");
    options(addPeriod, periods, "day");
    library.querySelector("[data-card-add]").onclick = function () {
      cards.push({
        id: "card-" + Date.now(),
        metric: addMetric.value,
        period: addPeriod.value,
        size: "normal",
      });
      save();
    };
    edit.addEventListener("click", function () {
      var editing = grid.classList.toggle("is-editing");
      edit.setAttribute("aria-expanded", editing ? "true" : "false");
      addOpen.hidden = !editing;
      if (!editing) library.hidden = true;
    });
    addOpen.addEventListener("click", function () {
      library.hidden = !library.hidden;
      if (!library.hidden)
        library.querySelector("[data-card-add-metric]").focus();
    });
  });
})();

(function dashboardRecordPanels() {
  window.addEventListener("load", function () {
    document
      .querySelectorAll("[data-dashboard-record]")
      .forEach(function (button) {
        button.addEventListener("click", function () {
          var name = button.dataset.dashboardRecord;
          document
            .querySelectorAll("[data-dashboard-record]")
            .forEach(function (item) {
              item.classList.toggle("is-active", item === button);
            });
          document
            .querySelectorAll("[data-dashboard-record-panel]")
            .forEach(function (panel) {
              panel.hidden = panel.dataset.dashboardRecordPanel !== name;
            });
        });
      });
    document
      .querySelectorAll("[data-dashboard-panel]")
      .forEach(function (button) {
        button.addEventListener("click", function () {
          var panel = document.getElementById(button.dataset.dashboardPanel);
          if (panel) panel.hidden = !panel.hidden;
        });
      });
    document.querySelectorAll("[data-quick-remove]").forEach(function (button) {
      button.addEventListener("click", function () {
        var row = button.closest("[data-quick-row]");
        if (!row) return;
        row.querySelector("input[name$=_label]").value = "";
        row.querySelector("input[name$=_value]").value = "";
        row.classList.add("is-cleared");
      });
    });
  });
})();
