// The fetch stub of the Home / Practice scenario harness (home_render.mjs):
// scenario routes first, then the boot routes from boot-fetch.mjs.

import { bootBodyKey, jsonResponse } from "./boot-fetch.mjs";

// A scenario route answers any request whose method matches and whose URL
// matches the `url` regular expression, ahead of the boot routes. Routes added later (by a step)
// take precedence, so a step can change what a boot GET returns. A route
// without a body answers an empty body with its status. A route with
// `"hold": "name"` answers only when a `{ "release": "name" }` step runs.
function routeResponse(controls, method, url) {
  const routes = controls.routes;
  for (let i = routes.length - 1; i >= 0; i -= 1) {
    const route = routes[i];
    if ((route.method || "GET") !== method || !new RegExp(route.url).test(url)) continue;
    const status = route.status || 200;
    // `"bodies": [...]` answers successive requests with successive bodies
    // (one job id per uploaded file), repeating the last one.
    if (route.bodies) {
      route.calls = (route.calls || 0) + 1;
      return jsonResponse(route.bodies[Math.min(route.calls, route.bodies.length) - 1], status);
    }
    const respond = () => ("body" in route
      ? jsonResponse(route.body, status)
      : new Response(null, { status }));
    if (!route.hold) return respond();
    return new Promise((resolveHeld) => {
      (controls.held[route.hold] ||= []).push(() => resolveHeld(respond()));
    });
  }
  return null;
}

export function makeFetchStub(bodies, controls) {
  // Routes come from boot-fetch.mjs; the body is taken from `bodies[key]`
  // so a scenario's overrides flow through.
  return async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const method = (init && init.method) || "GET";
    // A scenario route may answer a mutating call the scenario drives on
    // purpose (a confirmed delete, a preference toggle).
    const routed = routeResponse(controls, method, url);
    if (routed) return routed;
    // Any other mutating call is save/discard/delete/upload wiring the
    // scenario did not drive, so it fired during render — a regression.
    // Fail loudly rather than answering a benign 200 that would let it pass
    // silently (mirrors the unrouted-GET throw below).
    if (method !== "GET") {
      throw new Error(
        `harness fetch stub received an unexpected ${method} ${url}. ` +
          "No scenario route answers it, so save/discard/delete/upload " +
          "wiring fired during render.",
      );
    }
    const key = bootBodyKey(url);
    if (key === "preferences" && controls.delayPreferencesPastSafety) {
      return new Promise((resolvePreferences) => {
        controls.resolvePreferences = () => resolvePreferences(jsonResponse(bodies[key]));
      });
    }
    if (key) return jsonResponse(bodies[key]);
    throw new Error(
      `harness fetch stub has no route for ${url}. ` +
        "If this is an intentional new boot-time call, add a route in " +
        "boot-fetch.mjs (BOOT_ROUTES and defaultBootBodies()).",
    );
  };
}
