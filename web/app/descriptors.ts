import type { LayoutBlock } from "./application/generated";
export type Block = LayoutBlock;
export interface OfferableBlock { type: string; repeatable?: boolean }

// ---- pure descriptor reducers (return NEW arrays; never mutate input) ----

function cloneBlock(block: Block) {
  return {
    id: block.id,
    type: block.type,
    fields: Array.isArray(block.fields) ? block.fields.slice() : [],
  };
}

export function indexOfId(blocks: readonly Block[], id: string) {
  for (let i = 0; i < blocks.length; i++) {
    if (blocks[i].id === id) return i;
  }
  return -1;
}

// Move the block at `fromIndex` so it sits at `toIndex` (clamped).
export function reorder(blocks: readonly Block[], fromIndex: number, toIndex: number) {
  const next = blocks.map(cloneBlock);
  if (fromIndex < 0 || fromIndex >= next.length) return next;
  const clampedTo = Math.max(0, Math.min(next.length - 1, toIndex));
  const [moved] = next.splice(fromIndex, 1);
  next.splice(clampedTo, 0, moved);
  return next;
}

// Move the block with id `id` to `toIndex`.
export function move(blocks: readonly Block[], id: string, toIndex: number) {
  const from = indexOfId(blocks, id);
  if (from === -1) return blocks.map(cloneBlock);
  return reorder(blocks, from, toIndex);
}

// Remove (hide) the block with id `id`.
export function hide(blocks: readonly Block[], id: string) {
  return blocks.filter((b) => b.id !== id).map(cloneBlock);
}

// Append a block. No-op if a block with the same id already exists.
export function addBlock(blocks: readonly Block[], block: Block) {
  if (indexOfId(blocks, block.id) !== -1) return blocks.map(cloneBlock);
  return blocks.map(cloneBlock).concat([cloneBlock(block)]);
}

// Replace the field list of the block with id `id`.
export function setFields(blocks: readonly Block[], id: string, fields: string[]) {
  return blocks.map((b) =>
    b.id === id ? { id: b.id, type: b.type, fields: fields.slice() } : cloneBlock(b),
  );
}

// Swap one field id for another within a block, preserving position.
export function swapField(blocks: readonly Block[], id: string, oldField: string, newField: string) {
  return blocks.map((b) => {
    if (b.id !== id) return cloneBlock(b);
    const fields = Array.isArray(b.fields) ? b.fields.slice() : [];
    const at = fields.indexOf(oldField);
    if (at !== -1) fields[at] = newField;
    return { id: b.id, type: b.type, fields: fields };
  });
}

// The lowest "<prefix>-N" id not already used in `blocks`. Stateless, so it
// never collides with ids carried over from a saved layout.
export function nextUniqueId(blocks: readonly Block[], prefix: string) {
  let n = 0;
  let id;
  do { n += 1; id = prefix + "-" + n; } while (indexOfId(blocks, id) !== -1);
  return id;
}

// The blocks a surface may add right now, given the current layout and a cap.
// `offerable` is the caller's catalog of {type, repeatable, ...}: a repeatable
// block (e.g. metric_channel) is always offered; a non-repeatable one only if
// it isn't already present (so it reads as "re-show"). Empty once at the cap.
export function addableBlocks<T extends OfferableBlock>(blocks: readonly Block[], offerable: readonly T[] | null | undefined, cap?: number) {
  if (cap != null && blocks.length >= cap) return [];
  const present: Record<string, boolean> = Object.create(null);
  blocks.forEach((b) => { present[b.type] = true; });
  return (offerable || []).filter((o) => o.repeatable || !present[o.type]);
}


export function createBlockRegistry<Context>() {
  // ---- block registry (type -> render fn) ----

  const registry: Record<string, (block: Block, context: Context) => Node | null> = Object.create(null);

  function registerBlock(type: string, renderFn: (block: Block, context: Context) => Node | null) {
    registry[type] = renderFn;
  }

  // Resolve the layout a surface should render: prefer a saved layout (from the
  // prefs store), keeping only blocks with a registered renderer and unique ids
  // (a stale type or a dup can't brick the surface); fall back to `fallback`
  // when there is no usable saved layout. No DOM/argument side effects, but reads
  // the module-level registry (so register renderers before calling). Dropped
  // blocks are logged, mirroring renderLayout's unknown-type warning.
  function reconcile(saved: readonly Block[] | null | undefined, fallback: readonly Block[]) {
    const fallbackBlocks = (fallback || []).map(cloneBlock);
    if (!Array.isArray(saved) || saved.length === 0) return fallbackBlocks;
    const seen: Record<string, boolean> = Object.create(null);
    const kept: Block[] = [];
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

  function getRenderer(type: string) {
    return registry[type] || null;
  }

  // Render a layout into a container element. Each block's render fn receives
  // (block, ctx) and returns a DOM node (or null to skip). Unknown types are
  // skipped (logged) rather than throwing, so a stale saved layout degrades
  // gracefully. DOM-dependent; the pure reducers above carry the tested logic.
  function renderLayout(container: Element | null, blocks: readonly Block[], ctx: Context) {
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
      const node = renderFn(block, ctx);
      if (node) container.appendChild(node);
    });
  }

  return {registerBlock, reconcile, getRenderer, renderLayout};
}

// The headline metrics every surface leads with — one canonical default
// field per family (registry policy: resonance = formant dispersion in Hz,
// never a 0-100 score). Mirrors the server's _HEADLINE_METRIC_KEYS
// (api.py), which is what GET /sessions serves headlines for. Home's
// standing-strip channels and Studio's key numbers both derive from this
// list so the surfaces cannot drift onto different metric sets or labels.
export const HEADLINE_METRICS = [
  { key: "f0", label: "Median pitch" },
  { key: "formant_dispersion", label: "Resonance · formant disp." },
  { key: "pitch_expressiveness", label: "Expressiveness" },
];
