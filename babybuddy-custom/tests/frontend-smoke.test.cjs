const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const projectRoot = path.resolve(__dirname, "..");

function runScript(relativePath, context) {
  const source = fs.readFileSync(path.join(projectRoot, relativePath), "utf8");
  vm.runInNewContext(source, context, { filename: relativePath });
}

test("advanced form state uses the callback payload", () => {
  const stored = new Map();
  const jquery = () => ({ off() {}, on() {} });
  const context = {
    Date,
    Math,
    PullToRefresh: {},
    console,
    document: {
      addEventListener() {},
      documentElement: { dataset: {} },
      querySelector() {
        return null;
      },
    },
    jQuery: jquery,
    localStorage: {
      getItem(key) {
        return stored.get(key);
      },
      setItem(key, value) {
        stored.set(key, value);
      },
    },
    window: {
      addEventListener() {},
      clearTimeout() {},
      setInterval() {
        return 1;
      },
      setTimeout() {
        return 1;
      },
    },
    $: jquery,
  };

  runScript("babybuddy/static_src/js/babybuddy.js", context);
  context.BabyBuddy.RememberAdvancedToggle({ newState: "open" });

  assert.equal(stored.get("advancedForm"), "open");
});

test("control tower polls conservatively and backs off after a failure", async () => {
  const timers = [];
  const listeners = {};
  const tower = { dataset: { childId: "7", childSlug: "test-child" } };
  const document = {
    hidden: false,
    addEventListener(name, callback) {
      listeners[name] = callback;
    },
    getElementById(id) {
      if (id === "dashboard-control-tower") return tower;
      if (id === "dashboard-pages") return {};
      return null;
    },
    querySelector() {
      return null;
    },
    querySelectorAll() {
      return [];
    },
  };
  const context = {
    Boolean,
    Date,
    FormData: class {},
    IntersectionObserver: undefined,
    Math,
    URLSearchParams,
    console,
    document,
    fetch() {
      return Promise.reject(new Error("offline"));
    },
    window: {
      clearTimeout() {},
      confirm() {
        return false;
      },
      location: { reload() {} },
      matchMedia() {
        return { matches: true };
      },
      setInterval() {
        return 1;
      },
      setTimeout(callback, delay) {
        timers.push({ callback, delay });
        return timers.length;
      },
    },
  };

  runScript("control_tower/static_src/js/dashboard.js", context);
  assert.equal(timers[0].delay, 15000);

  timers[0].callback();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(timers[1].delay, 30000);

  document.hidden = true;
  listeners.visibilitychange();
  assert.equal(timers.length, 2);
});
