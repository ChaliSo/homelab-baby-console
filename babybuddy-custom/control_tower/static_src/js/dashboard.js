(function () {
  "use strict";
  var tower = document.getElementById("dashboard-control-tower");
  var pages = document.getElementById("dashboard-pages");
  if (!tower || !pages) return;
  var childId = tower.dataset.childId;
  var slug = tower.dataset.childSlug;
  var pollTimer;
  var pollFailures = 0;
  function json(url, options) {
    return fetch(
      url,
      Object.assign(
        {
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
        },
        options || {},
      ),
    ).then(function (r) {
      return r.json().then(function (data) {
        if (!r.ok) throw new Error(data.detail || "请求失败");
        return data;
      });
    });
  }
  function pollDelay() {
    return document.querySelector("[data-sleep-focus]") ? 5000 : 15000;
  }
  function schedulePoll(delay) {
    window.clearTimeout(pollTimer);
    if (document.hidden) return;
    pollTimer = window.setTimeout(refreshIfStateChanged, delay || pollDelay());
  }
  function refreshIfStateChanged() {
    json("/control-api/status/?baby_id=" + encodeURIComponent(childId))
      .then(function (state) {
        pollFailures = 0;
        var focus = Boolean(document.querySelector("[data-sleep-focus]"));
        if (Boolean(state.active) !== focus) {
          window.location.reload();
          return;
        }
        schedulePoll();
      })
      .catch(function () {
        pollFailures += 1;
        schedulePoll(Math.min(60000, pollDelay() * Math.pow(2, pollFailures)));
      });
  }
  document.addEventListener("visibilitychange", function () {
    window.clearTimeout(pollTimer);
    if (!document.hidden) refreshIfStateChanged();
  });
  schedulePoll();
  function csrf() {
    var field = document.querySelector(
      "#control-tower-csrf input[name=csrfmiddlewaretoken]",
    );
    return field ? field.value : "";
  }
  function dashboardPost(url, body) {
    return json(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(body || {}),
    });
  }
  var editor = document.querySelector("[data-timeline-editor]");
  if (editor) {
    var editing = null,
      editorFields = editor.querySelector("[data-timeline-editor-fields]"),
      editorError = editor.querySelector("[data-timeline-editor-error]");
    function field(label, name, type, value, options) {
      var html = "<label>" + label;
      if (options) {
        html += '<select name="' + name + '">';
        options.forEach(function (o) {
          html +=
            '<option value="' +
            o[0] +
            '"' +
            (String(value) === String(o[0]) ? " selected" : "") +
            ">" +
            o[1] +
            "</option>";
        });
        html += "</select>";
      } else {
        html +=
          '<input name="' +
          name +
          '" type="' +
          type +
          '" value="' +
          String(value == null ? "" : value)
            .replace(/&/g, "&amp;")
            .replace(/"/g, "&quot;") +
          '">';
      }
      return html + "</label>";
    }
    function render(kind, data) {
      var f = data.fields;
      editor.querySelector("[data-timeline-editor-title]").textContent =
        data.title;
      var html = "";
      if (kind === "feeding") {
        html += field("时间", "time", "datetime-local", f.time);
        html += field("数量（ml）", "amount", "number", f.amount);
        html += field("类型", "type", "select", f.type, [
          ["formula", "配方奶"],
          ["breast milk", "母乳"],
          ["fortified breast milk", "强化母乳"],
          ["solid food", "辅食"],
        ]);
      } else if (kind === "sleep") {
        html += field("开始", "start", "datetime-local", f.start);
        html += field("结束", "end", "datetime-local", f.end);
        html +=
          '<label class="tower-check"><input name="nap" type="checkbox"' +
          (f.nap ? " checked" : "") +
          "> 小睡</label>";
      } else if (kind === "diaper") {
        html += field("时间", "time", "datetime-local", f.time);
        html += field("类型", "type", "select", f.type, [
          ["wet", "湿尿片"],
          ["solid", "排便"],
          ["mixed", "湿尿片 + 排便"],
        ]);
      } else {
        html += field("时间", "time", "datetime-local", f.time);
        html += field("名称", "name", "text", f.name);
        html += field("剂量", "dosage", "number", f.dosage);
        html += field("单位", "dosage_unit", "select", f.dosage_unit, [
          ["ml", "ml"],
          ["mg", "mg"],
          ["drops", "滴"],
          ["tablets", "片"],
        ]);
      }
      editorFields.innerHTML = html;
    }
    document.querySelectorAll("[data-record-kind]").forEach(function (button) {
      button.addEventListener("click", function () {
        editing = {
          kind: button.dataset.recordKind,
          id: button.dataset.recordId,
        };
        editorError.hidden = true;
        json(
          "/children/" +
            encodeURIComponent(slug) +
            "/control/records/" +
            editing.kind +
            "/" +
            editing.id +
            "/",
        )
          .then(function (data) {
            render(editing.kind, data);
            editor.showModal();
          })
          .catch(function () {
            window.location.href = button.dataset.recordFallback;
          });
      });
    });
    editor
      .querySelector("[data-timeline-editor-close]")
      .addEventListener("click", function () {
        editor.close();
      });
    editor
      .querySelector("[data-timeline-editor-delete]")
      .addEventListener("click", function () {
        if (editing && window.confirm("删除这条记录？")) {
          json(
            "/children/" +
              encodeURIComponent(slug) +
              "/control/records/" +
              editing.kind +
              "/" +
              editing.id +
              "/",
            {
              method: "DELETE",
              headers: { "X-CSRFToken": csrf() },
              credentials: "same-origin",
            },
          ).then(function () {
            window.location.reload();
          });
        }
      });
    editor
      .querySelector("[data-timeline-editor-form]")
      .addEventListener("submit", function (event) {
        event.preventDefault();
        if (!editing) return;
        var values = {};
        new FormData(event.currentTarget).forEach(function (value, key) {
          values[key] = value;
        });
        values.nap = event.currentTarget.elements.nap
          ? event.currentTarget.elements.nap.checked
          : false;
        dashboardPost(
          "/children/" +
            encodeURIComponent(slug) +
            "/control/records/" +
            editing.kind +
            "/" +
            editing.id +
            "/",
          values,
        )
          .then(function () {
            window.location.reload();
          })
          .catch(function (error) {
            editorError.textContent = error.message;
            editorError.hidden = false;
          });
      });
  }
  function scrollToPage(target) {
    var page = document.getElementById(target);
    if (page) page.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  var openSleep = document.querySelector("[data-sleep-open]");
  if (openSleep)
    openSleep.addEventListener("click", function () {
      scrollToPage("sleep-screen");
    });
  var returnDashboard = document.querySelector("[data-dashboard-return]");
  if (returnDashboard)
    returnDashboard.addEventListener("click", function () {
      scrollToPage("control-screen");
    });
  document.querySelectorAll("[data-page-dot]").forEach(function (dot) {
    dot.addEventListener("click", function () {
      scrollToPage(dot.dataset.pageTarget);
    });
  });
  var start = document.querySelector("[data-sleep-start]");
  if (start)
    start.addEventListener("click", function () {
      dashboardPost(
        "/children/" + encodeURIComponent(slug) + "/control/sleep/start/",
      ).then(function () {
        window.location.reload();
      });
    });
  var focus = document.querySelector("[data-sleep-focus]");
  if (focus) {
    var clock = focus.querySelector("[data-sleep-clock]");
    function tick() {
      var started = Date.parse(focus.dataset.startedAt);
      var s = Math.max(0, Math.floor((Date.now() - started) / 1000));
      var h = Math.floor(s / 3600),
        m = Math.floor((s % 3600) / 60),
        q = s % 60;
      clock.textContent = [h, m, q]
        .map(function (v) {
          return String(v).padStart(2, "0");
        })
        .join(":");
    }
    tick();
    window.setInterval(tick, 1000);
    var stop = focus.querySelector("[data-sleep-stop]");
    stop.addEventListener("click", function () {
      if (window.confirm("结束本次睡眠？"))
        dashboardPost(
          "/children/" + encodeURIComponent(slug) + "/control/sleep/stop/",
        ).then(function () {
          window.location.reload();
        });
    });
  }
  function sheet(name) {
    return document.querySelector('[data-night-sheet="' + name + '"]');
  }
  var feedButton = document.querySelector("[data-night-feeding]");
  if (feedButton)
    feedButton.addEventListener("click", function () {
      sheet("feeding").showModal();
    });
  var diaperButton = document.querySelector("[data-night-diaper]");
  if (diaperButton)
    diaperButton.addEventListener("click", function () {
      sheet("diaper").showModal();
    });
  document.querySelectorAll("[data-amount]").forEach(function (button) {
    button.addEventListener("click", function () {
      sheet("feeding").querySelector("input").value = button.dataset.amount;
    });
  });
  var feedingForm = document.querySelector('[data-night-form="feeding"]');
  if (feedingForm)
    feedingForm.addEventListener("submit", function (event) {
      event.preventDefault();
      dashboardPost(
        "/children/" + encodeURIComponent(slug) + "/control/night-feeding/",
        { amount: feedingForm.elements.amount.value },
      ).then(function () {
        sheet("feeding").close();
      });
    });
  document.querySelectorAll("[data-diaper]").forEach(function (button) {
    button.addEventListener("click", function () {
      dashboardPost(
        "/children/" + encodeURIComponent(slug) + "/control/night-diaper/",
        { kind: button.dataset.diaper },
      ).then(function () {
        sheet("diaper").close();
      });
    });
  });
  var dots = document.querySelectorAll("[data-page-dot]");
  var controlScreen = document.getElementById("control-screen");
  var memory = document.querySelector("[data-memory-screen]");
  var sleepScreen = document.getElementById("sleep-screen");
  if (controlScreen && "IntersectionObserver" in window) {
    new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            dots.forEach(function (dot) {
              dot.classList.toggle(
                "is-active",
                dot.dataset.pageTarget === "control-screen",
              );
            });
          }
        });
      },
      { threshold: 0.65 },
    ).observe(controlScreen);
  }
  if (sleepScreen && "IntersectionObserver" in window) {
    new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            dots.forEach(function (dot) {
              dot.classList.toggle(
                "is-active",
                dot.dataset.pageTarget === "sleep-screen",
              );
            });
          }
        });
      },
      { threshold: 0.65 },
    ).observe(sleepScreen);
  }
  if (memory && "IntersectionObserver" in window) {
    new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            dots.forEach(function (dot) {
              dot.classList.toggle(
                "is-active",
                dot.dataset.pageTarget === "memory-screen",
              );
            });
          }
        });
      },
      { threshold: 0.65 },
    ).observe(memory);
  }
  if (sleepScreen) {
    window.requestAnimationFrame(function () {
      scrollToPage("sleep-screen");
    });
  }
})();
