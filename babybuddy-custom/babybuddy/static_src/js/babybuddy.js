if (typeof jQuery === "undefined") {
  throw new Error("Baby Buddy requires jQuery.");
}

/**
 * Baby Buddy Namespace
 *
 * Default namespace for the Baby Buddy app.
 *
 * @type {{}}
 */
var BabyBuddy = (function () {
  return {};
})();

/**
 * Apply the signed-in user's visual preference before the rest of the UI
 * becomes interactive. Auto follows the family's day/night rhythm rather
 * than the device's often-bright display setting.
 */
BabyBuddy.Theme = (function () {
  var refreshTimer;
  var boundaryTimer;

  function isNightTime(now) {
    var hour = now.getHours();
    // Family schedule: bright from 08:00 inclusive until 20:00; the low
    // luminance Sleep Mode starts precisely at 20:00 and ends at 08:00.
    return hour >= 20 || hour < 8;
  }

  function updateThemeColor(isNight) {
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute("content", isNight ? "#171d29" : "#e8edf0");
    }
  }

  function apply() {
    var mode = document.documentElement.dataset.colorMode || "classic";
    var isNight =
      mode === "night" ||
      ((mode === "classic" || mode === "system") && isNightTime(new Date()));
    document.documentElement.dataset.bsTheme = isNight ? "dark" : "light";
    document.documentElement.dataset.towerTheme = isNight ? "night" : "bright";
    updateThemeColor(isNight);
  }

  function scheduleBoundaryRefresh() {
    window.clearTimeout(boundaryTimer);
    var now = new Date();
    var next = new Date(now);
    next.setSeconds(1, 0);
    if (now.getHours() < 8) {
      next.setHours(8, 0, 1, 0);
    } else if (now.getHours() < 20) {
      next.setHours(20, 0, 1, 0);
    } else {
      next.setDate(next.getDate() + 1);
      next.setHours(8, 0, 1, 0);
    }
    boundaryTimer = window.setTimeout(
      function () {
        apply();
        scheduleBoundaryRefresh();
      },
      Math.max(1000, next.getTime() - now.getTime()),
    );
  }

  apply();
  scheduleBoundaryRefresh();
  refreshTimer = window.setInterval(apply, 60 * 1000);
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) {
      apply();
      scheduleBoundaryRefresh();
    }
  });
  return { apply: apply, isNightTime: isNightTime };
})();

/**
 * Pull to refresh.
 *
 * @type {{init: BabyBuddy.PullToRefresh.init, onRefresh: BabyBuddy.PullToRefresh.onRefresh}}
 */
BabyBuddy.PullToRefresh = (function (ptr) {
  return {
    init: function () {
      ptr.init({
        mainElement: "body",
        onRefresh: this.onRefresh,
      });
    },

    onRefresh: function () {
      window.location.reload();
    },
  };
})(PullToRefresh);

/**
 * Fix for duplicate form submission from double pressing submit
 */
function preventDoubleSubmit() {
  return false;
}
$("form").off("submit", preventDoubleSubmit);
$("form").on("submit", function () {
  $(this).on("submit", preventDoubleSubmit);
});

BabyBuddy.RememberAdvancedToggle = function (ptr) {
  localStorage.setItem("advancedForm", ptr.newState);
};

(function toggleAdvancedFields() {
  window.addEventListener("load", function () {
    if (localStorage.getItem("advancedForm") !== "open") {
      return;
    }

    document.querySelectorAll(".advanced-fields").forEach(function (node) {
      node.open = true;
    });
  });
})();

/** Keep the desktop rail compact and give each icon an accessible tooltip. */
(function compactSidebarNavigation() {
  window.addEventListener("load", function () {
    var sidebar = document.querySelector(".app-sidebar");
    if (!sidebar) {
      return;
    }
    document.body.classList.remove("sidebar-collapsed");
    sidebar.querySelectorAll(".nav-link").forEach(function (link) {
      var label = link.textContent.replace(/\s+/g, " ").trim();
      if (label) {
        link.setAttribute("data-tooltip", label);
        link.setAttribute("title", label);
      }
    });
  });
})();

/**
 * On phones the same navigation becomes an off-canvas drawer. Bootstrap
 * continues to own the collapse mechanics; this only coordinates the page
 * backdrop, keyboard close action, and navigation-link close behavior.
 */
(function mobileDrawerNavigation() {
  window.addEventListener("load", function () {
    var drawer = document.getElementById("navbar-app");
    var backdrop = document.getElementById("mobile-nav-backdrop");
    var toggle = document.getElementById("mobile-nav-toggle");
    if (!drawer || !backdrop) {
      return;
    }

    function closeDrawer() {
      if (window.bootstrap && window.bootstrap.Collapse) {
        window.bootstrap.Collapse.getOrCreateInstance(drawer).hide();
      }
    }

    drawer.addEventListener("show.bs.collapse", function () {
      document.body.classList.add("mobile-nav-open");
      if (toggle) {
        toggle.setAttribute("aria-label", "关闭导航");
      }
    });

    drawer.addEventListener("hidden.bs.collapse", function () {
      document.body.classList.remove("mobile-nav-open");
      if (toggle) {
        toggle.setAttribute("aria-label", "打开导航");
      }
    });

    backdrop.addEventListener("click", closeDrawer);

    drawer
      .querySelectorAll("[data-mobile-nav-close]")
      .forEach(function (button) {
        button.addEventListener("click", closeDrawer);
      });

    document.addEventListener("keydown", function (event) {
      if (
        event.key === "Escape" &&
        document.body.classList.contains("mobile-nav-open")
      ) {
        closeDrawer();
      }
    });

    drawer
      .querySelectorAll("a.nav-link:not(.dropdown-toggle), .dropdown-item")
      .forEach(function (link) {
        link.addEventListener("click", function () {
          if (link.getAttribute("href") !== "#") {
            closeDrawer();
          }
        });
      });
  });
})();
