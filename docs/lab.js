"use strict";

const $ = id => document.getElementById(id);
const tr = locale.text;
const scenarios = {
  slow: ["Switch providers", "The primary sent a role and heartbeats, then missed its first-output deadline. The gateway discarded the role. Only the backup reached the client."],
  broken: ["Stop the stream", "The client already received “Pier” when the primary disconnected. The gateway closed the stream with an error. No backup was called."],
  invalid: ["Drop the bad frame", "The primary sent invalid JSON before any text. The gateway discarded the incomplete response and tried the backup."],
  steady: ["Stay on primary", "The first text arrived within the deadline. One provider sent all three text fragments, usage and the final [DONE] marker."]
};
const scenariosCN = {
  slow: ["切到备用节点", "主节点只发来了角色帧和心跳，迟迟没返回正文。网关丢弃了缓存的角色帧，客户端只看到了备用节点的回答。"],
  broken: ["就此停止", "主节点断开前，客户端已经看到了“Pier”。网关返回错误并结束响应，没有再请求备用节点。"],
  invalid: ["丢弃损坏的数据帧", "第一段文本还没到，主节点就发来了无效的 JSON。网关丢弃了这段不完整的响应，改用备用节点。"],
  steady: ["由主节点完成", "第一段文本按时到达。主节点依次发回三段文本、用量和结束标记 [DONE]。"]
};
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
const lanesCN = { primary:"主节点", backup:"备用节点", client:"客户端" };
const laneName = id => tr(id, lanesCN[id]);
const buttons = document.querySelectorAll("[data-case]");
const scrub = $("scrub");
let trace, duration, frame = 0;
const harbor = createHarbor(() => {
  stop();
  render(+scrub.value, false);
});

function node(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}

function buildTimeline() {
  const root = $("lanes");
  const scale = node("div", "", "scale");
  root.replaceChildren(scale);
  for (let i = 0; i <= 4; i++) {
    scale.append(node("span", Math.round(duration * i / 4) + (i === 4 ? " ms" : "")));
  }
  for (const name of ["primary", "backup", "client"]) {
    const lane = node("div", "", "lane " + name);
    root.append(lane);
    lane.append(node("b", tr(name[0].toUpperCase() + name.slice(1), lanesCN[name])));
    const own = trace.events.filter(e => e.lane === name && e.kind !== "send");
    if (!own.length) continue;
    const start = own[0].ms;
    const end = own.at(-1);
    const fault = ["eof", "bad", "close"].includes(end.kind);
    const bar = node("div", "", fault ? "track fault" : "track");
    bar.style.left = start * 100 / duration + "%";
    bar.style.width = (end.ms - start) * 100 / duration + "%";
    lane.append(bar);
    for (const e of own) {
      if (e.kind !== "token") continue;
      const mark = node("i", "", "token");
      mark.style.left = e.ms * 100 / duration + "%";
      lane.append(mark);
    }
  }
  root.append(node("div", "", "cursor"));
}

function describe(e) {
  if (e.kind === "token") return tr("Text ", "文本 ") + JSON.stringify(e.detail);
  return tr(e.detail, detailsCN[e.detail] ?? e.detail);
}

function render(ms, sync = true) {
  const t = Math.min(duration, Math.max(ms, 0));
  scrub.value = t;
  if (sync) harbor.scrub(t);
  const occurred = trace.events.filter(e => e.ms <= t);
  const last = occurred.at(-1);
  const received = occurred.filter(e => e.lane === "client");
  const tokens = received.filter(e => e.kind === "token");
  const terminal = received.find(e => e.kind === "done" || e.kind === "error");
  $("clock").textContent = t.toFixed(1) + " / " + duration.toFixed(1) + " ms";
  document.querySelector(".cursor").style.left = t * 100 / duration + "%";
  $("answer").textContent = tokens.map(e => e.detail).join("") || tr("Waiting…", "等待响应…");
  $("terminal").textContent = terminal ? terminal.detail : (tokens.length ? tr("streaming", "接收中") : "");
  $("terminal").classList.toggle("fault", terminal?.kind === "error");
  $("provider").textContent = received.some(e => e.kind === "headers") ? laneName(trace.route) : "—";
  $("first").textContent = tokens.length ? tokens[0].ms.toFixed(2) + " ms" : "—";
  $("attempts").textContent = occurred.filter(e => e.kind === "open").length;
  $("event").textContent = last.ms.toFixed(2) + " ms · " + laneName(last.lane) + " · " + describe(last);
  scrub.setAttribute("aria-valuetext", $("event").textContent);
  for (const row of $("rows").children) row.classList.toggle("current", row.sectionRowIndex === occurred.length - 1);
  $("play").textContent = frame ? tr("Pause", "暂停") : t >= duration ? tr("Replay", "重播") : tr("Play", "播放");
}

function stop() {
  cancelAnimationFrame(frame);
  frame = 0;
}

function select(id) {
  stop();
  trace = window.FERRY_TRACES.find(t => t.id === id);
  duration = trace.events.at(-1).ms;
  scrub.max = duration;
  for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.case === id));
  renderDetails();
  render(duration, false);
  harbor.load(trace);
}

function renderDetails() {
  const id = trace.id;
  $("rows").replaceChildren(...trace.events.map(e => {
    const row = node("tr", "");
    for (const value of [e.ms.toFixed(2), laneName(e.lane), describe(e)]) row.append(node("td", value));
    return row;
  }));
  $("count").textContent = trace.events.length + tr(" events", " 条");
  $("decision").textContent = tr(scenarios[id][0], scenariosCN[id][0]);
  $("decision").parentElement.classList.toggle("fault", id === "broken");
  $("why").textContent = tr(
    scenarios[id][1] + " The primary had " + trace.budgetMs + " ms to start.",
    scenariosCN[id][1] + "主节点的首字时限为 " + trace.budgetMs + " 毫秒。"
  );
  buildTimeline();
}

document.addEventListener("languagechange", () => {
  renderDetails();
  render(+scrub.value, false);
  harbor.refresh();
});

for (const b of buttons) b.addEventListener("click", () => select(b.dataset.case));
scrub.addEventListener("input", () => { stop(); render(+scrub.value); });
$("step").addEventListener("click", () => {
  stop();
  render(trace.events.find(e => e.ms > +scrub.value)?.ms ?? 0);
});
$("play").addEventListener("click", () => {
  if (frame) {
    stop();
    render(+scrub.value);
    return;
  }
  const base = +scrub.value >= duration ? 0 : +scrub.value;
  const started = performance.now();
  function tick(now) {
    const next = base + (now - started) * duration / 4200;
    frame = next < duration ? requestAnimationFrame(tick) : 0;
    render(next);
  }
  frame = requestAnimationFrame(tick);
  render(base);
});
select("slow");
