import Module, { register } from "node:module";

register("./worker-url-hooks.mjs", import.meta.url);

// CommonJS harnesses load modules through require(), which the ESM hook above
// never sees; route their `?worker&url` imports to the same fixture URL.
const fixture = new URL("./worker-url-fixture.cjs", import.meta.url).pathname;
const resolveFilename = Module._resolveFilename;
Module._resolveFilename = function (request, ...rest) {
  if (request.endsWith("?worker&url")) return fixture;
  return resolveFilename.call(this, request, ...rest);
};
