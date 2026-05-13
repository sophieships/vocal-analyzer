// Stable DOM serializer for the analyzer dashboard golden test.
//
// Produces a normalized HTML representation that is stable across runs:
// attribute order is alphabetic, whitespace is canonicalized, <script>
// nodes are stripped, and a denylist of volatile attributes is removed
// before emit. The output is line-oriented so diffs against the
// committed golden are human-readable.

const SKIP_TAGS = new Set(["SCRIPT"]);

// Attributes whose values are non-deterministic across runs (set by JS
// against measured layout, etc.). Anything in this set is dropped
// entirely from the serialized output. Be conservative: only add
// attributes that demonstrably flake.
//
// Tooltip element IDs (`tile-tip-N`) and the matching `aria-describedby`
// pointers are NOT in this set — they are generated from a monotonic
// counter that starts at 0 on every harness boot, so they are
// deterministic for a fixed fixture and we want them captured.
const VOLATILE_ATTRS = new Set();

function attrIsVolatile(name) {
  return VOLATILE_ATTRS.has(name);
}

function escapeAttr(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}

function escapeText(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function collapseWhitespace(text) {
  // Collapse runs of whitespace (including newlines) to a single space.
  // Preserve a single leading/trailing space so adjacent inline elements
  // don't visually run together.
  return text.replace(/\s+/g, " ");
}

function serializeElement(el, depth, out) {
  if (SKIP_TAGS.has(el.tagName)) return;

  const indent = "  ".repeat(depth);
  const tag = el.tagName.toLowerCase();

  const attrs = [];
  for (const attr of el.attributes) {
    if (attrIsVolatile(attr.name)) continue;
    attrs.push([attr.name, attr.value]);
  }
  attrs.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));

  const attrStr = attrs.map(([n, v]) => ` ${n}="${escapeAttr(v)}"`).join("");

  const voidTags = new Set([
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
  ]);

  if (voidTags.has(tag)) {
    out.push(`${indent}<${tag}${attrStr} />`);
    return;
  }

  const children = Array.from(el.childNodes).filter((node) => {
    if (node.nodeType === 1) return !SKIP_TAGS.has(node.tagName);
    if (node.nodeType === 3) return node.textContent.trim().length > 0;
    return false;
  });

  if (children.length === 0) {
    out.push(`${indent}<${tag}${attrStr}></${tag}>`);
    return;
  }

  // If only text content, emit on a single line.
  if (children.length === 1 && children[0].nodeType === 3) {
    const text = collapseWhitespace(children[0].textContent).trim();
    out.push(`${indent}<${tag}${attrStr}>${escapeText(text)}</${tag}>`);
    return;
  }

  out.push(`${indent}<${tag}${attrStr}>`);
  for (const child of children) {
    if (child.nodeType === 1) {
      serializeElement(child, depth + 1, out);
    } else if (child.nodeType === 3) {
      const text = collapseWhitespace(child.textContent).trim();
      if (text.length > 0) {
        out.push(`${"  ".repeat(depth + 1)}${escapeText(text)}`);
      }
    }
  }
  out.push(`${indent}</${tag}>`);
}

export function serialize(root) {
  const out = [];
  serializeElement(root, 0, out);
  return out.join("\n") + "\n";
}
