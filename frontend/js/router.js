/** Client-side History router with clean view lifecycle teardown. */

const routes = [];
let activeScreen = null;
let onNotFound = null;

export function registerRoute(pattern, handler) {
  const keys = [];
  const regexStr = pattern
    .replace(/\/:([a-zA-Z0-9_]+)/g, (_, key) => {
      keys.push(key);
      return "/([^/]+)";
    })
    .replace(/\//g, "\\/");
  routes.push({
    regex: new RegExp(`^${regexStr}$`),
    keys,
    handler,
  });
}

export function setFallbackRoute(handler) {
  onNotFound = handler;
}

export function navigate(path, { replace = false } = {}) {
  if (window.location.pathname + window.location.search !== path) {
    const method = replace ? "replaceState" : "pushState";
    window.history[method]({}, "", path);
  }
  renderCurrentRoute();
}

export function renderCurrentRoute() {
  if (activeScreen && typeof activeScreen.destroy === "function") {
    activeScreen.destroy();
    activeScreen = null;
  }

  const pathname = window.location.pathname || "/";
  for (const route of routes) {
    const match = pathname.match(route.regex);
    if (match) {
      const params = {};
      route.keys.forEach((key, idx) => {
        params[key] = decodeURIComponent(match[idx + 1]);
      });
      activeScreen = route.handler(params) || null;
      return;
    }
  }

  if (onNotFound) {
    activeScreen = onNotFound() || null;
  }
}

export function startRouter() {
  window.addEventListener("popstate", () => {
    renderCurrentRoute();
  });
  renderCurrentRoute();
}
