"use strict";

const $ = id => document.getElementById(id);
const tr = locale.text;
const detailsCN = {
  "Received the request": "收到请求",
  "Received the selected role": "收到所选节点的角色帧",
  "Sent the assistant role": "发出 assistant 角色帧",
  "Sent malformed JSON": "发出无效的 JSON",
  "Upstream generator closed": "上游生成器关闭",
  "Sent stop, usage and [DONE]": "发出停止原因、用量和 [DONE]",
  "Closed without [DONE]": "连接关闭，未收到 [DONE]",
  "HTTP 200 via primary": "主节点返回 HTTP 200",
  "HTTP 200 via backup": "备用节点返回 HTTP 200",
  "9 fixture tokens": "样例用量为 9 个 token"
};
const lanesCN = {primary: "主节点", backup: "备用节点", client: "客户端"};
const laneName = id => tr(id[0].toUpperCase() + id.slice(1), lanesCN[id]);
const buttons = [...document.querySelectorAll("[data-case]")];
const scrub = $("scrub");
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const drawHarbor = createHarbor();
let run, frame = 0, playing = false, startTime = 0, lastIndex = -1;

function node(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}

function describe(e) {
  if (e.kind === "token") return tr("Text ", "文本 ") + JSON.stringify(e.detail);
  return tr(e.detail, detailsCN[e.detail] ?? e.detail);
}

function recording(trace) {
  const find = (lane, ...kinds) => trace.events.find(e =>
    e.lane === lane && kinds.includes(e.kind))?.ms ?? Infinity;
  const end = trace.events.at(-1).ms;
  const first = find("client", "token");
  const headers = find("client", "headers");
  const fallback = find("backup", "open");
  // The backup may accept the request before the primary logs cancellation.
  const fault = Math.min(find("primary", "close", "bad", "eof"), fallback);

  // Only presentation time is stretched. Each anchor maps to an actual
  // event, and the scrubber and all readouts stay in recorded milliseconds.
  const anchors = [[0, 0]];
  if (Number.isFinite(fallback)) {
    anchors.push([1650, fault], [3100, first], [5600, end]);
  } else if (Number.isFinite(fault)) {
    anchors.push([1800, first], [3750, fault], [4300, end]);
  } else {
    anchors.push([1800, first], [4650, end]);
  }
  const interpolate = (value, axis) => {
    const index = anchors.findIndex(point => point[axis] >= value);
    if (index === -1) return anchors.at(-1)[1 - axis];
    if (index === 0) return 0;
    const a = anchors[index - 1], b = anchors[index];
    const fraction = (value - a[axis]) / (b[axis] - a[axis]);
    return a[1 - axis] + fraction * (b[1 - axis] - a[1 - axis]);
  };
  return {
    trace, end, first, headers, fault, fallback, length: anchors.at(-1)[0],
    recorded: elapsed => interpolate(elapsed, 0),
    elapsed: ms => interpolate(ms, 1)
  };
}

function buildTimeline() {
  const root = $("lanes");
  const scale = node("div", "", "scale");
  root.replaceChildren(scale);
  for (let i = 0; i <= 4; i++) {
    scale.append(node("span", Math.round(run.end * i / 4) + (i === 4 ? " ms" : "")));
  }
  for (const name of ["primary", "backup", "client"]) {
    const lane = node("div", "", "lane " + name);
    root.append(lane);
    lane.append(node("b", laneName(name)));
    const events = run.trace.events.filter(e => e.lane === name && e.kind !== "send");
    if (!events.length) continue;
    const start = events[0].ms;
    const end = events.at(-1);
    const track = node("div", "", "track");
    track.style.left = start * 100 / run.end + "%";
    track.style.width = (end.ms - start) * 100 / run.end + "%";
    const fill = node("div", "", "fill");
    const progress = node("div", "", "progress");
    const guide = track.cloneNode(false);
    guide.classList.add("guide");
    track.append(fill);
    progress.append(track);
    lane.append(guide, progress);
    for (const e of events) {
      if (e.kind !== "token") continue;
      const mark = node("i", "", "token");
      mark.style.left = (e.ms - start) * 100 / (end.ms - start) + "%";
      fill.append(mark);
    }
    if (["eof", "bad", "close", "error"].includes(end.kind)) {
      const mark = node("i", "×", "fault-mark");
      mark.style.left = end.ms * 100 / run.end + "%";
      lane.append(mark);
    }
  }
  root.append(node("div", "", "cursor"));
}

function buildDetails() {
  const rows = run.trace.events.map(e => {
    const row = node("tr", "");
    const jump = node("button", e.ms.toFixed(2));
    jump.setAttribute("aria-label", tr("Jump to ", "跳转至 ") + e.ms.toFixed(2) + " ms");
    jump.addEventListener("click", () => seek(e.ms));
    const time = node("td", "");
    time.append(jump);
    row.append(time, node("td", laneName(e.lane)), node("td", describe(e)));
    return row;
  });
  $("rows").replaceChildren(...rows);
  $("count").textContent = rows.length + tr(" events", " 条");
  const late = run.trace.id === "broken" || run.trace.id === "steady";
  $("compare").querySelector("span").textContent = late
    ? tr("Try before first text", "试试首字前超时") : tr("Try after “Pier”", "试试发出“Pier”后断流");
  $("compare").dataset.target = late ? "slow" : "broken";
  buildTimeline();
  lastIndex = -1;
}

// Do not reveal a completed result at an earlier point in the recording.
function explain(ms) {
  const {trace, headers, end, fault, fallback} = run;
  const failed = ms >= fault;
  const broken = failed && trace.id === "broken";
  const bad = trace.id === "invalid";
  let title, why;
  if (broken) {
    title = tr("No switch allowed", "不能切换节点");
    why = ms < end
      ? tr("The primary closed after “Pier”. A second answer cannot continue this stream.",
        "主节点在“Pier”之后断开。此时不能用另一个节点续写。")
      : tr("The client already had “Pier”. It gets an error instead of [DONE]. No backup was called.",
        "客户端已经收到“Pier”。网关返回错误，没有发出 [DONE]，也没有调用备用节点。");
  } else if (failed && ms < headers) {
    title = tr("Safe to switch", "可以切换节点");
    why = bad
      ? tr("The primary sent invalid JSON. No text reached the client, so the gateway can retry.",
        "主节点返回了无效 JSON。客户端还没收到正文，网关可以换一个节点重试。")
      : tr("The primary missed its " + trace.budgetMs + " ms deadline. A role frame alone does not commit the stream.",
        "主节点超过了 " + trace.budgetMs + " 毫秒首字时限。只有角色帧，网关仍可以重试。");
  } else if (ms >= end && ms >= fallback) {
    title = tr("Switched to backup", "已切换到备用节点");
    why = bad
      ? tr("The gateway discarded invalid JSON before any text went out. Only the backup’s answer reached the client.",
        "主节点在首字前发来无效 JSON。网关丢弃了这个数据帧，客户端只收到备用节点的回答。")
      : tr("No text arrived within " + trace.budgetMs + " ms. The gateway discarded the primary’s role frame and delivered only the backup’s answer.",
        trace.budgetMs + " 毫秒内没有正文。网关丢弃主节点的角色帧，客户端只收到备用节点的回答。");
  } else if (ms >= end) {
    title = tr("No switch needed", "无需切换");
    why = tr("The primary sent all three text fragments, usage and [DONE]. The backup stayed idle.",
      "主节点发回了三段正文、用量和结束标记 [DONE]，备用节点始终待命。");
  } else if (ms >= headers) {
    title = tr("Route locked", "响应节点已确定");
    why = tr("Response headers are out. If the stream breaks now, another provider cannot take over.",
      "网关已发出响应头。此后即使断流，也不能换一个节点续写。");
  } else {
    title = tr("Switch still possible", "仍可切换节点");
    why = tr("The gateway buffers the role frame until there’s an answer. Nothing has reached the client yet.",
      "网关会先缓存角色帧，等待正文。客户端还没收到响应。");
  }
  const root = $("decision").closest(".decision");
  root.classList.toggle("fault", broken);
  if ($("decision").textContent !== title) $("decision").textContent = title;
  if ($("why").textContent !== why) $("why").textContent = why;
}

function describePosition(events, t) {
  const last = events.at(-1);
  const received = events.filter(e => e.lane === "client");
  const tokens = received.filter(e => e.kind === "token");
  const terminal = received.find(e => e.kind === "done" || e.kind === "error");
  const selected = received.some(e => e.kind === "headers");
  $("answer").textContent = tokens.map(e => e.detail).join("") || tr("Waiting…", "等待响应…");
  $("answer").classList.toggle("waiting", !tokens.length);
  $("terminal").textContent = terminal ? terminal.detail : tokens.length ? tr("streaming", "接收中") : "";
  $("terminal").classList.toggle("fault", terminal?.kind === "error");
  $("http").textContent = selected ? "HTTP " + run.trace.http : "";
  $("provider").textContent = selected ? laneName(run.trace.route) : "—";
  $("first").textContent = tokens.length ? tokens[0].ms.toFixed(2) + " ms" : "—";
  $("attempts").textContent = events.filter(e => e.kind === "open").length;
  const label = last.ms.toFixed(2) + " ms · " + laneName(last.lane) + " · " + describe(last);
  $("event").textContent = label;
  scrub.setAttribute("aria-valuetext", label);
  const inspect = $("inspect");
  const landmark = Number.isFinite(run.fault) ? run.fault : run.first;
  const atLandmark = last.ms === landmark;
  const target = atLandmark ? run.end : landmark;
  inspect.textContent = atLandmark ? tr("View result", "查看结果") : {
    slow: tr("View timeout", "查看超时"),
    broken: tr("View disconnect", "查看断流"),
    invalid: tr("View bad frame", "查看坏帧"),
    steady: tr("View first text", "查看首字")
  }[run.trace.id];
  inspect.dataset.ms = target;
  inspect.title = inspect.textContent + " · " + target.toFixed(2) + " ms";
  for (const row of $("rows").children) row.classList.toggle("current", row.sectionRowIndex === events.length - 1);
  document.querySelector(".lane.primary").classList.toggle("failed", t >= run.fault);
  document.querySelector(".lane.client").classList.toggle("failed", terminal?.kind === "error");
  explain(t);
}

function render(ms) {
  const t = Math.round(Math.min(run.end, Math.max(ms, 0)) * 100) / 100;
  const position = t * 100 / run.end + "%";
  scrub.value = t;
  scrub.style.setProperty("--position", position);
  $("lanes").style.setProperty("--position", position);
  $("clock").textContent = t.toFixed(2) + " / " + run.end.toFixed(2) + " ms";
  const events = run.trace.events.filter(e => e.ms <= t);
  const changed = lastIndex !== events.length;
  if (changed) {
    describePosition(events, t);
    lastIndex = events.length;
  }
  if (!playing || !reduced.matches || changed) {
    drawHarbor(run, t, run.elapsed(t) / run.length, playing && !reduced.matches);
  }
  const action = playing ? tr("Pause", "暂停") : t >= run.end ? tr("Replay", "重播") : tr("Play", "播放");
  if ($("play").textContent !== action || !$("source").textContent) {
    $("play").textContent = action;
    $("source").textContent = action;
    $("preview").setAttribute("aria-label", action);
    $("preview").title = action;
    $("previewGlyph").setAttribute("d", playing ? "M3 2h3v10H3zm5 0h3v10H8z" : "M3 1l10 6-10 6Z");
  }
}

function seek(ms) {
  cancelAnimationFrame(frame);
  playing = false;
  render(ms);
}

function tick(now) {
  const elapsed = Math.max(now - startTime, 0);
  if (elapsed >= run.length) return seek(run.end);
  const ms = run.recorded(elapsed);
  if (reduced.matches) {
    const events = run.trace.events.filter(e => e.ms <= ms);
    if (events.length !== lastIndex) render(events.at(-1).ms);
  } else render(ms);
  frame = requestAnimationFrame(tick);
}

function toggle() {
  if (playing) return seek(+scrub.value);
  const from = +scrub.value >= run.end ? 0 : +scrub.value;
  playing = true;
  startTime = performance.now() - run.elapsed(from);
  render(from);
  frame = requestAnimationFrame(tick);
}

function select(id, animate) {
  cancelAnimationFrame(frame);
  playing = false;
  run = recording(window.FERRY_TRACES.find(t => t.id === id));
  scrub.max = run.end;
  for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.case === id));
  buildDetails();
  if (animate && !reduced.matches) {
    scrub.value = 0;
    toggle();
  } else render(run.end);
}

function step(direction) {
  const ms = +scrub.value;
  const next = direction > 0 ? run.trace.events.find(e => e.ms > ms)
    : run.trace.events.slice().reverse().find(e => e.ms < ms);
  seek(next?.ms ?? (direction > 0 ? 0 : run.end));
}

document.addEventListener("languagechange", () => {
  buildDetails();
  render(+scrub.value);
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden && playing) seek(+scrub.value);
});
reduced.addEventListener("change", () => {
  lastIndex = -1;
  seek(+scrub.value);
});
buttons.forEach((b, i) => {
  b.addEventListener("click", () => select(b.dataset.case, true));
  b.addEventListener("keydown", e => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    buttons[(i + (e.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length].focus();
  });
});
scrub.addEventListener("input", () => seek(+scrub.value));
scrub.addEventListener("keydown", e => {
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    step(e.key === "ArrowRight" ? 1 : -1);
  } else if (e.key === " ") {
    e.preventDefault();
    toggle();
  }
});
$("step").addEventListener("click", () => step(1));
$("previous").addEventListener("click", () => step(-1));
$("inspect").addEventListener("click", e => seek(+e.currentTarget.dataset.ms));
$("play").addEventListener("click", toggle);
$("preview").addEventListener("click", toggle);
$("compare").addEventListener("click", e => {
  select(e.currentTarget.dataset.target, true);
  buttons.find(b => b.dataset.case === run.trace.id).focus({preventScroll: true});
  document.querySelector(".harbor").scrollIntoView({block: "nearest", behavior: reduced.matches ? "instant" : "smooth"});
});

const lanes = $("lanes");
function seekLane(e) {
  const rect = lanes.getBoundingClientRect();
  seek((e.clientX - rect.left) / rect.width * run.end);
}
lanes.addEventListener("pointerdown", e => {
  if (e.button !== 0 || !e.isPrimary) return;
  lanes.setPointerCapture(e.pointerId);
  seekLane(e);
});
lanes.addEventListener("pointermove", e => {
  if (lanes.hasPointerCapture(e.pointerId)) seekLane(e);
});
const query = new URLSearchParams(location.search);
const initial = buttons.find(b => b.dataset.case === query.get("case"));
select(initial?.dataset.case ?? "slow", query.get("play") === "1");
