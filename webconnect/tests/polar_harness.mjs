// Drives the real polar.js against a tiny fake DOM and page context and prints a JSON report (used by test_wcon_polar.py).
import { pathToFileURL } from "node:url";
import path from "node:path";

class Node_ {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.hidden = false; this.disabled = false; this.handlers = {}; this.className = ""; this._text = ""; }
  get textContent() { return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); }
  set textContent(v) { this._text = String(v); this.children = []; }
  append(...k) { this.children.push(...k); } replaceChildren(...k) { this._text = ""; this.children = k; }
  setAttribute(k, v) { this.attrs[k] = v; } removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(n, f) { (this.handlers[n] ||= []).push(f); }
}
globalThis.document = { createElement: (t) => new Node_(t), createElementNS: (_, t) => new Node_(t) };
globalThis.setInterval = () => 0;

const page = await import(pathToFileURL(path.resolve(process.argv[2], "polar.js")).href);

const all = (node, test, out = []) => {
  if (!node || typeof node === "string") return out;
  if (test(node)) out.push(node);
  node.children.forEach((c) => all(c, test, out));
  return out;
};
const shown = (root, cls) => all(root, (n) => n.className.split(" ").includes(cls)).filter((n) => !n.hidden).map((n) => n.textContent);
const button = (root, label) => all(root, (n) => n.tag === "button" && n.textContent === label)[0];

/** Open the page on a Master offering *operations*, feed it *pictures* in turn and report what it shows after each. */
function drive(operations, pictures) {
  const on = {};
  const catalogue = new Map(operations.map((op) => [op.name, op]));
  const sent = [];
  let refreshed = 0;
  const ctx = {
    catalogue, on: (name, fn) => { (on[name] ||= []).push(fn); }, live: true,
    can: (name) => catalogue.get(name)?.available === true, why: (name) => catalogue.get(name)?.reason || "",
    run: async (name) => { sent.push(name); return { status: "ok" }; },
    refreshCatalogue: () => { refreshed += 1; },
  };
  const { el: root } = page.polarPage(ctx);
  const views = pictures.map((value) => {
    on.state.forEach((fn) => fn({ key: "polar.state", value }));
    const verify = button(root, "Verify");
    const results = all(root, (n) => n.className === "polar-guides")[0];
    const card = all(root, (n) => n.children.includes(results))[0];
    return {
      text: root.textContent, arrows: shown(root, "polar-arrow"), amounts: shown(root, "polar-amount"),
      complete: shown(root, "polar-complete").join(""), advice: shown(root, "polar-advice").join(""),
      total: shown(root, "polar-total").join(""), arrowsFirst: card.children[0] === results,
      verify: verify ? { hidden: verify.hidden, disabled: verify.disabled, className: verify.className } : null,
    };
  });
  const verify = button(root, "Verify");
  verify?.handlers.click.forEach((fn) => fn());
  return { views, refreshed, sent };
}

const cases = JSON.parse(process.argv[3]);
console.log(JSON.stringify({
  distances: [45, 0.4, 59.6, 90, 3597, 7200].map(page.polarDistance),
  ages: [5, 100, 6000].map(page.polarAge),
  ...Object.fromEntries(Object.entries(cases).map(([name, c]) => [name, drive(c.operations, c.pictures)])),
}));
process.exit(0);
