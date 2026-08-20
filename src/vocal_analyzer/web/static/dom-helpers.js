/*
 * Shared DOM element builder — window.vaDom.el.
 *
 * The single canonical el(tag, opts) for every surface. It supersedes the four
 * near-identical local copies that used to live in home.js / practice.js /
 * settings.js / studio.js (issue #334) and is the builder the benchmarks
 * dashboard uses in place of innerHTML string-building (issue #329).
 *
 * Options are the UNION of those four variants, so every existing call site
 * keeps its exact prior semantics:
 *
 *   class     -> node.className = value                 (truthy only)
 *   text      -> node.textContent = String(value)       (skipped when null/undefined)
 *   attrs     -> setAttribute(k, v) for each key
 *   style     -> setAttribute("style", value)           (truthy only; undefined is skipped)
 *   title     -> node.title = value                     (property; studio.js set it this way)
 *   on        -> addEventListener(evt, handler) for each key
 *   children  -> appendChild(child) for each truthy child (falsy children skipped)
 *
 * Built with createElement/textContent/setAttribute only — never a raw-HTML
 * setter (the security rule in AGENTS.md, enforced by the summary.js and
 * benchmarks.js static tests). Pure DOM construction with no surface state, so
 * this loads before every surface script in index.html.
 */
(function () {
  "use strict";

  function el(tag, opts) {
    var node = document.createElement(tag);
    opts = opts || {};
    if (opts.class) node.className = opts.class;
    if (opts.text != null) node.textContent = String(opts.text);
    if (opts.attrs) {
      Object.keys(opts.attrs).forEach(function (k) {
        node.setAttribute(k, opts.attrs[k]);
      });
    }
    if (opts.style) node.setAttribute("style", opts.style);
    if (opts.title) node.title = opts.title;
    if (opts.on) {
      Object.keys(opts.on).forEach(function (evt) {
        node.addEventListener(evt, opts.on[evt]);
      });
    }
    (opts.children || []).forEach(function (child) {
      if (child) node.appendChild(child);
    });
    return node;
  }

  window.vaDom = window.vaDom || {};
  window.vaDom.el = el;
})();
