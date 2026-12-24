// The Polar alignment page: the Solve screen's polar-alignment routine, for someone standing at the mount with a phone
// or tablet. polar.start measures with plate solves and then keeps solving while the altitude and azimuth knobs
// are turned; the error, its trend and where the pole lies in the frame arrive as the observable state "polar.state"
// on every change, so the readouts follow the knobs without polling. polar.status is read once on opening and as a
// slow fallback in case the stream is down.

import { el } from "./dom.js";
import { badges, describe, lineChart, messenger, operationTracker, poller, svg } from "./common.js";

const BAND = { good: "on", fair: "warn", poor: "bad" };
const RATING = { good: "Good", fair: "Fair", poor: "Poor" };
const MIN_RANGE_ARCMIN = 5;               // the plot never zooms in tighter than this, so a small error looks small

/** An angle as a polar-alignment screen reads it: 45″, 3′12″ or 1°02′05″. */
export function formatAngle(arcsec) {
  const total = Math.round(Math.abs(arcsec));
  const degrees = Math.floor(total / 3600), minutes = Math.floor((total % 3600) / 60), seconds = total % 60;
  if (degrees) return `${degrees}°${String(minutes).padStart(2, "0")}′${String(seconds).padStart(2, "0")}″`;
  if (minutes) return `${minutes}′${String(seconds).padStart(2, "0")}″`;
  return `${seconds}″`;
}

/** The pole (X) against the point the axis aims at (circle, fixed at the centre); bring the X into the circle. */
function targetPlot(offset) {
  const size = 240, mid = size / 2;
  const root = svg("svg", { viewBox: `0 0 ${size} ${size}`, class: "chart polar-target", role: "img" });
  root.append(svg("line", { x1: 0, x2: size, y1: mid, y2: mid, class: "chart-zero" }),
    svg("line", { x1: mid, x2: mid, y1: 0, y2: size, class: "chart-zero" }),
    svg("circle", { cx: mid, cy: mid, r: 14, class: "polar-axis", fill: "none" }));
  if (!offset) {
    const t = svg("text", { x: mid, y: size - 10, class: "chart-empty", "text-anchor": "middle" });
    t.textContent = "No field geometry from this solver";
    root.append(t);
    return root;
  }
  const range = Math.max(MIN_RANGE_ARCMIN, Math.abs(offset[0]) * 1.2, Math.abs(offset[1]) * 1.2);
  const px = (v) => Math.max(10, Math.min(size - 10, mid + (v / range) * (mid - 12)));
  const x = px(offset[0]), y = px(offset[1]);
  root.append(svg("line", { x1: x - 8, y1: y - 8, x2: x + 8, y2: y + 8, class: "polar-pole" }),
    svg("line", { x1: x - 8, y1: y + 8, x2: x + 8, y2: y - 8, class: "polar-pole" }));
  const label = svg("text", { x: 4, y: 12, class: "chart-label" });
  label.textContent = `± ${range.toFixed(1)}′`;
  root.append(label);
  return root;
}

// What the page says, worked out from the Master's polar.state (the same rules as the MobileConnect apps). Every field
// added for Verify may be missing: an older Master sends none of them.

/**
 * How far an adjuster has to go, for a Master that sends no text for it: degrees from 1° up, arcminutes to one decimal
 * down to 1′, arcseconds below that. The unit is chosen after rounding, so a small error never reads zero.
 */
export function polarDistance(arcsec) {
  const value = Math.abs(arcsec);
  const seconds = Math.round(value);
  if (seconds < 60) return `${seconds}″`;
  if (Math.round(value / 60 * 10) < 600) return `${(value / 60).toFixed(1)}′`;
  return `${(value / 3600).toFixed(1)}°`;
}

/**
 * One of polar.state.error.guides. Within measurement error there is no arrow to follow; while verifying there is none
 * either, because turning a knob then spoils the measurement.
 */
export function polarGuide(guide, verifying = false) {
  const done = guide.done === true;
  const within = !done && guide.within_error === true;
  const amount = guide.amount ?? polarDistance(guide.arcsec || 0);
  const arrow = verifying || within ? null : done ? "✓" : { left: "←", right: "→", up: "↑", down: "↓" }[guide.direction] ?? null;
  const words = verifying ? "Wait: verifying" : done ? `${guide.name}: aligned`
    : within ? "Within measurement error" : `Move ${guide.direction}`;
  return { arrow, words, amount, done: done && !verifying };
}

/** Null hides the Verify button: the Master does not offer polar.verify. It stands out when the Master recommends it. */
export function polarVerify(offered, recommended) {
  if (!offered) return null;
  const enabled = offered.available === true;
  return { enabled, prominent: enabled && recommended === true };
}

const NO_VERIFY_ADVICE = " Without a Verify button: stop, then start polar alignment again.";

/** A Master message as this page shows it: its advice for apps with no Verify button comes off where there is one. */
export function polarMessage(message, offersVerify) {
  return offersVerify && message.endsWith(NO_VERIFY_ADVICE) ? message.slice(0, -NO_VERIFY_ADVICE.length) : message;
}

/** "Complete" is only ever said of a current reading of a running alignment that the Master calls aligned. */
export function polarComplete(picture) {
  return !!(picture?.running && picture.error?.aligned && !picture.stale);
}

/** What phase the run is in, in words. */
export function polarPhaseTitle(picture) {
  const { phase, step, steps = 3 } = picture;
  if (phase === "measuring" && picture.measuring_for === "verify") {
    return step ? `Verifying: position ${step} of ${steps}` : "Verifying: do not touch the adjusters";
  }
  if (phase === "measuring") return step ? `Measuring: position ${step} of ${steps}` : "Preparing: checking where the mount points";
  if (phase === "adjusting") return "Adjusting: turn the altitude and azimuth knobs";
  return picture.stopped ? "Stopped" : "Finished";
}

/** How long ago something was measured. */
export function polarAge(seconds) {
  if (seconds < 90) return `${Math.max(seconds, 0)} s ago`;
  if (seconds < 5400) return `${Math.floor((seconds + 30) / 60)} min ago`;
  return `${Math.floor((seconds + 1800) / 3600)} h ago`;
}

/** One adjuster: a big arrow for which way, how far to go, and a tick once there. */
function guideCard(guide, verifying) {
  const shown = polarGuide(guide, verifying);
  return el("div", { className: `polar-guide ${shown.done ? "done" : ""}` },
    el("div", { className: "polar-arrow", "aria-hidden": "true" }, shown.arrow ?? "–"),
    el("div", {}, shown.words),
    el("div", { className: "polar-amount" }, shown.amount));
}

export function polarPage(ctx) {
  const notice = el("div", { className: "notice warn", hidden: true });
  const flags = el("div", { className: "badges" });
  const messageNode = el("div", { className: "message", role: "status" });
  const say = messenger(messageNode);
  const bar = el("progress", { max: 1, hidden: true });
  const progressText = el("div", { className: "message" });
  const phaseText = el("div", { className: "message", role: "status", "aria-live": "polite" });
  const total = el("div", { className: "polar-total", "aria-live": "polite" }, "—");
  const reading = el("div", { className: "message", role: "status" });
  const warning = el("div", { className: "notice warn", hidden: true });
  const stages = el("div", { className: "polar-stages" });
  const setup = el("ul", {});
  const setupCard = el("div", { className: "card" }, el("h3", {}, "Before you start"), setup);
  const arrows = el("div", { className: "polar-guides", "aria-live": "polite" });
  const complete = el("div", { className: "polar-complete", role: "status", hidden: true });
  const advice = el("div", { className: "polar-advice", role: "status", hidden: true });
  const messageText = el("div", { className: "message" });
  const measured = el("div", { className: "message" });
  const hint = el("div", { className: "dim" });
  const plotBox = el("div", { className: "chart-box" });
  const trendBox = el("div", { className: "chart-box" });
  const log = el("ul", { className: "log" });

  const field = (label, props) => { const input = el("input", props); return { input, node: el("label", {}, label, input) }; };
  const exposure = field("Exposure (s)", { type: "number", inputMode: "decimal", min: "0.001", max: "600", step: "any", value: "5" });
  const settle = field("Settle (s)", { type: "number", inputMode: "decimal", min: "0", max: "60", step: "any", value: "5" });
  const step = field("Turn between solves (°)", { type: "number", inputMode: "decimal", min: "5", max: "60", step: "any", value: "30" });
  const direction = el("select", {}, el("option", { value: "east" }, "East"), el("option", { value: "west" }, "West"));
  const refraction = el("input", { type: "checkbox", checked: true });
  const zenith = el("input", { type: "checkbox" });

  const start = el("button", { type: "button", className: "primary" }, "Start polar alignment");
  const verify = el("button", { type: "button", hidden: true }, "Verify");
  const stop = el("button", { type: "button", className: "danger" }, "Stop");
  let steps = [];                              // from polar.status only; the state stream does not repeat it

  // The results come first and the arrows lead them: whatever comes and goes is below, so nothing moves them while a knob
  // is being turned.
  const root = el("div", {}, el("h2", {}, "Polar alignment"), notice, stages, setupCard,
    el("div", { className: "card" }, arrows, complete, advice, phaseText, messageText, warning, total, reading, measured, hint),
    el("div", { className: "card" }, flags, el("div", { className: "row" }, start, verify, stop), bar, progressText, messageNode),
    el("div", { className: "grid" },
      el("div", { className: "card" }, el("h3", {}, "Pole and axis"), plotBox),
      el("div", { className: "card" }, el("h3", {}, "Error over time"), trendBox)),
    el("details", { className: "card" }, el("summary", {}, "Settings"),
      el("div", { className: "row" }, exposure.node, settle.node), el("div", { className: "row" }, step.node,
        el("label", {}, "Turn the mount", direction)),
      el("label", { className: "check" }, refraction, " Allow for atmospheric refraction"),
      el("label", { className: "check" }, zenith, " Go to the zenith and check the mount first")),
    el("h3", {}, "Log"), el("div", { className: "card" }, log));
  operationTracker(ctx, "polar.", bar, progressText);

  let last = null;
  const secondsSince = (at) => Math.round(Date.now() / 1000 - at);
  /** Which reading the figures are and how old, so an unchanged or stale error is never mistaken for a fresh one. */
  function drawReading() {
    // The total above is followed from the last measurement as the knobs are turned, so that is shown apart from it.
    const { total_arcsec: real, measured_at: at } = last?.verify || {};
    measured.textContent = real == null ? "" : `Last measured: ${formatAngle(real)}${at ? `, ${polarAge(secondsSince(at))}` : ""}`;
    if (!last?.reading) { reading.textContent = ""; return; }
    const age = last.measured_at ? Math.max(0, secondsSince(last.measured_at)) : null;
    const taken = last.running && age !== null ? `, taken ${age} s ago` : "";
    reading.textContent = last.stale ? `OUT OF DATE. Reading ${last.reading}${taken}. ${last.problem}`
      : `Reading ${last.reading}${taken}.${last.running ? "" : " Not running, so this will not update."}`;
  }
  setInterval(drawReading, 1000);
  const verifying = () => !!(last?.running && last.phase === "measuring" && last.measuring_for === "verify");
  function draw() {
    const known = ctx.catalogue.has("polar.status");
    const why = ctx.why("polar.start");
    const running = !!last?.running;
    notice.hidden = !known || running || ctx.can("polar.start") || !why;
    notice.textContent = `Polar alignment is not available: ${why}.`;
    start.disabled = !ctx.can("polar.start");
    stop.disabled = !ctx.can("polar.stop");
    const offers = ctx.catalogue.has("polar.verify");
    const recommended = running && last.verify?.recommended === true;
    const button = polarVerify(ctx.catalogue.get("polar.verify"), recommended);
    verify.hidden = !button;
    verify.disabled = !ctx.can("polar.verify");
    verify.className = button?.prominent && !verify.disabled ? "primary" : "";
    verify.title = verify.disabled ? ctx.why("polar.verify") : "";
    complete.hidden = !polarComplete(last);
    complete.textContent = `✓ Polar alignment complete. Tighten the mount, then press ${offers ? "Verify to check it held, or Stop" : "Stop"}.`;
    advice.hidden = !(offers && recommended && complete.hidden);
    advice.textContent = advice.hidden ? "" : `Verify recommended. ${last.verify.reason || ""}`.trim();
    // These carry the Master's words, which depend on whether there is a Verify button to press.
    messageText.textContent = polarMessage(last?.message || "", offers);
    log.replaceChildren(...(last?.log || []).slice().reverse().map((l) => el("li", {}, polarMessage(l, offers))));
    const stage = running ? (last.phase === "adjusting" ? 2 : 1) : last?.phase === "finished" && last.error ? 2 : 0;
    stages.replaceChildren(...["1. Set up", "2. Measure", "3. Adjust"].map((name, i) =>
      el("span", { className: i === stage ? "current" : "" }, name)));
    setupCard.hidden = stage !== 0 || !steps.length;
    setup.replaceChildren(...steps.map((s) => el("li", {}, s)));
    const band = last?.error?.quality;
    const doing = running ? (last.phase === "adjusting" ? "Adjusting" : verifying() ? "Verifying" : "Measuring")
      : last?.phase === "finished" ? (last.stopped ? "Stopped" : "Finished") : "Idle";
    badges(flags, [[doing,
      running ? "warn" : ""], ...(band ? [[`Error ${band}`, BAND[band]]] : [])]);
  }

  // The Master says whether polar.verify can run only in the catalogue, which the page otherwise reads again only when the
  // lease changes: read it again whenever the run moves on.
  let seen = "";
  function drawPicture(picture) {
    last = picture;
    if (picture?.setup) steps = picture.setup;
    const error = picture?.error;
    phaseText.textContent = picture?.phase ? polarPhaseTitle(picture) : "";
    const spread = error?.uncertainty_arcsec == null ? "" : ` ± ${polarDistance(error.uncertainty_arcsec)}`;
    total.textContent = error ? `${formatAngle(error.total_arcsec)}${spread} ${RATING[error.quality] || ""}`.trim() : "—";
    warning.textContent = (picture?.warnings || []).join(" ");
    warning.hidden = !warning.textContent;
    drawReading();
    total.className = `polar-total ${error?.quality || ""}`;
    // A Master without guides (older than this page) still gets its two written instructions.
    arrows.replaceChildren(...(error?.guides ? error.guides.map((g) => guideCard(g, verifying()))
      : [error?.azimuth_advice, error?.altitude_advice].filter(Boolean).map((t) => el("div", {}, t))));
    hint.textContent = !error ? "" : picture.target_offset_arcmin
      ? "Turn the altitude and azimuth adjusters to bring the X (the pole) into the circle (where the axis points)."
      : "This solver gives no field geometry, so the X and circle can't be drawn; follow the arrows above.";
    plotBox.replaceChildren(targetPlot(error ? picture.target_offset_arcmin : null));
    const series = [{ label: "Total error (″)", tone: "a", points: error?.trend || [] }];
    trendBox.replaceChildren(lineChart(series, { unit: "″", zero: true }));
    draw();
    const now = `${!!picture?.running}/${picture?.phase}/${picture?.measuring_for}`;
    if (now !== seen) {
      seen = now;
      ctx.refreshCatalogue();
    }
  }

  async function read() {
    if (!ctx.catalogue.has("polar.status")) return draw();
    const out = await ctx.run("polar.status");
    if (out.status === "ok") drawPicture(out.value);
  }
  const poll = poller(ctx, read, 10000);                      // the state stream does the live work; this is the fallback

  async function act(opName, args) {
    say("Starting…");
    const out = await ctx.run(opName, args);
    say(describe(out), out.status !== "ok");
  }
  start.addEventListener("click", () => act("polar.start", {
    exposure_s: parseFloat(exposure.input.value) || 5, settle_s: Math.max(0, parseFloat(settle.input.value) || 0),
    step_deg: parseFloat(step.input.value) || 30, direction: direction.value,
    refraction: refraction.checked, slew_from_zenith: zenith.checked }));
  verify.addEventListener("click", () => act("polar.verify", {}));
  stop.addEventListener("click", async () => { const out = await ctx.run("polar.stop"); say(describe(out, "Stopping."), out.status !== "ok"); });

  ctx.on("catalogue", draw);
  ctx.on("state", (d) => { if (d?.key === "polar.state" && d.value) drawPicture(d.value); });
  ctx.on("operation", ({ kind, payload }) => { if (kind === "OperationFinished" && String(payload.operation).startsWith("polar.")) poll.now(); });
  draw();
  return { el: root, show() { poll.start(); }, hide() { poll.stop(); } };
}
