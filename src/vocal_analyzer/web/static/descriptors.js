/*
 * Descriptor-driven layout primitives for the redesign.
 *
 * A surface renders from a `layout` descriptor — an ordered list of blocks
 * `{ id, type, fields? }` — through a block registry (type -> render fn). The
 * editability operations (PR 9) are then pure array transforms over that list:
 * reorder / move / hide / add / swap-field. Keeping them pure makes them
 * testable without the DOM and keeps "Customize" mode additive rather than a
 * per-surface rewrite.
 *
 * Buildless vanilla JS: attaches window.vaDescriptors in the browser and the
 * same object on globalThis under Node (so the pure reducers are unit-testable).
 */
(function (root) {
  "use strict";

  // ---- pure descriptor reducers (return NEW arrays; never mutate input) ----

  function cloneBlock(block) {
    return {
      id: block.id,
      type: block.type,
      fields: Array.isArray(block.fields) ? block.fields.slice() : [],
    };
  }

  function indexOfId(blocks, id) {
    for (let i = 0; i < blocks.length; i++) {
      if (blocks[i].id === id) return i;
    }
    return -1;
  }

  // Move the block at `fromIndex` so it sits at `toIndex` (clamped).
  function reorder(blocks, fromIndex, toIndex) {
    const next = blocks.map(cloneBlock);
    if (fromIndex < 0 || fromIndex >= next.length) return next;
    const clampedTo = Math.max(0, Math.min(next.length - 1, toIndex));
    const [moved] = next.splice(fromIndex, 1);
    next.splice(clampedTo, 0, moved);
    return next;
  }

  // Move the block with id `id` to `toIndex`.
  function move(blocks, id, toIndex) {
    const from = indexOfId(blocks, id);
    if (from === -1) return blocks.map(cloneBlock);
    return reorder(blocks, from, toIndex);
  }

  // Remove (hide) the block with id `id`.
  function hide(blocks, id) {
    return blocks.filter((b) => b.id !== id).map(cloneBlock);
  }

  // Append a block. No-op if a block with the same id already exists.
  function addBlock(blocks, block) {
    if (indexOfId(blocks, block.id) !== -1) return blocks.map(cloneBlock);
    return blocks.map(cloneBlock).concat([cloneBlock(block)]);
  }

  // Replace the field list of the block with id `id`.
  function setFields(blocks, id, fields) {
    return blocks.map((b) =>
      b.id === id ? { id: b.id, type: b.type, fields: fields.slice() } : cloneBlock(b),
    );
  }

  // Swap one field id for another within a block, preserving position.
  function swapField(blocks, id, oldField, newField) {
    return blocks.map((b) => {
      if (b.id !== id) return cloneBlock(b);
      const fields = Array.isArray(b.fields) ? b.fields.slice() : [];
      const at = fields.indexOf(oldField);
      if (at !== -1) fields[at] = newField;
      return { id: b.id, type: b.type, fields: fields };
    });
  }

  // ---- block registry (type -> render fn) ----

  const registry = Object.create(null);

  function registerBlock(type, renderFn) {
    registry[type] = renderFn;
  }

  // Resolve the layout a surface should render: prefer a saved layout (from the
  // prefs store), keeping only blocks with a registered renderer and unique ids
  // (a stale type or a dup can't brick the surface); fall back to `fallback`
  // when there is no usable saved layout. No DOM/argument side effects, but reads
  // the module-level registry (so register renderers before calling). Dropped
  // blocks are logged, mirroring renderLayout's unknown-type warning.
  function reconcile(saved, fallback) {
    const fallbackBlocks = (fallback || []).map(cloneBlock);
    if (!Array.isArray(saved) || saved.length === 0) return fallbackBlocks;
    const seen = Object.create(null);
    const kept = [];
    for (let i = 0; i < saved.length; i++) {
      const block = saved[i];
      let reason = null;
      if (!block || typeof block.id !== "string" || typeof block.type !== "string") reason = "malformed";
      else if (seen[block.id]) reason = "duplicate id";
      else if (typeof registry[block.type] !== "function") reason = "no renderer";
      if (reason) {
        if (typeof console !== "undefined") {
          console.warn("vaDescriptors.reconcile: dropping block", block && block.id, "(" + reason + ")");
        }
        continue;
      }
      seen[block.id] = true;
      kept.push(cloneBlock(block));
    }
    return kept.length ? kept : fallbackBlocks;
  }

  // The lowest "<prefix>-N" id not already used in `blocks`. Stateless, so it
  // never collides with ids carried over from a saved layout.
  function nextUniqueId(blocks, prefix) {
    let n = 0;
    let id;
    do { n += 1; id = prefix + "-" + n; } while (indexOfId(blocks, id) !== -1);
    return id;
  }

  // The blocks a surface may add right now, given the current layout and a cap.
  // `offerable` is the caller's catalog of {type, repeatable, ...}: a repeatable
  // block (e.g. metric_channel) is always offered; a non-repeatable one only if
  // it isn't already present (so it reads as "re-show"). Empty once at the cap.
  function addableBlocks(blocks, offerable, cap) {
    if (cap != null && blocks.length >= cap) return [];
    const present = Object.create(null);
    blocks.forEach((b) => { present[b.type] = true; });
    return (offerable || []).filter((o) => o.repeatable || !present[o.type]);
  }

  function getRenderer(type) {
    return registry[type] || null;
  }

  // Render a layout into a container element. Each block's render fn receives
  // (block, ctx) and returns a DOM node (or null to skip). Unknown types are
  // skipped (logged) rather than throwing, so a stale saved layout degrades
  // gracefully. DOM-dependent; the pure reducers above carry the tested logic.
  function renderLayout(container, blocks, ctx) {
    if (!container) return;
    while (container.firstChild) container.removeChild(container.firstChild);
    (blocks || []).forEach((block) => {
      const renderFn = registry[block.type];
      if (typeof renderFn !== "function") {
        if (typeof console !== "undefined") {
          console.warn("vaDescriptors: no renderer for block type", block.type);
        }
        return;
      }
      const node = renderFn(block, ctx || {});
      if (node) container.appendChild(node);
    });
  }

  // The headline metrics every surface leads with — one canonical default
  // field per family (registry policy: resonance = formant dispersion in Hz,
  // never a 0-100 score). Mirrors the server's _HEADLINE_METRIC_KEYS
  // (api.py), which is what GET /sessions serves headlines for. Home's
  // standing-strip channels and Studio's key numbers both derive from this
  // list so the surfaces cannot drift onto different metric sets or labels.
  const HEADLINE_METRICS = [
    { key: "f0", label: "Median pitch" },
    { key: "formant_dispersion", label: "Resonance · formant disp." },
    { key: "pitch_expressiveness", label: "Expressiveness" },
  ];

  root.vaDescriptors = {
    HEADLINE_METRICS: HEADLINE_METRICS,
    reorder: reorder,
    move: move,
    hide: hide,
    addBlock: addBlock,
    setFields: setFields,
    swapField: swapField,
    indexOfId: indexOfId,
    reconcile: reconcile,
    nextUniqueId: nextUniqueId,
    addableBlocks: addableBlocks,
    registerBlock: registerBlock,
    getRenderer: getRenderer,
    renderLayout: renderLayout,
  };
})(typeof window !== "undefined" ? window : globalThis);
