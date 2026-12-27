"use strict";

// The harbor has no clock of its own. Seeking, stepping and playing all draw
// from the same recorded instant as the event log and the client transcript.
function createHarbor() {
  const tr = locale.text;
  const out = $("outbound"), bend = $("diversion"), home = $("inbound");
  const ink = "#214f5b", sea = "#08796a", rust = "#af462a", idle = "#566f71";
  const water = "#a8c9c0";
  const length = new Map([out, bend, home].map(path => [path, path.getTotalLength()]));
  const ease = x => x * x * (3 - 2 * x);

  function dock(name, state, color) {
    const label = $(name + "State");
    if (label.textContent !== state) label.textContent = state;
    $(name + "Pier").style.color = color;
  }

  return function draw(run, ms, phase, motion) {
    const { trace, first, fault, fallback, end, headers } = run;
    const failed = ms >= fault;
    const diverted = ms >= fallback;
    const committed = ms >= headers;
    const returning = ms >= first;
    const cut = failed && trace.id === "broken";
    const done = ms >= end;
    const active = done ? tr("Done", "完成") : committed ? tr("Streaming", "输出中")
      : tr("Waiting", "等待中");
    const problem = cut ? tr("Cut short", "已中断") : trace.id === "invalid"
      ? tr("Bad frame", "坏帧") : tr("Timed out", "超时");
    dock("primary", failed ? problem : active, failed ? rust : committed ? sea : ink);
    dock("backup", diverted ? active : tr("Standby", "待命"), diverted ? sea : idle);

    out.style.stroke = failed ? rust : committed ? sea : ink;
    bend.style.stroke = diverted ? sea : water;
    home.style.stroke = diverted && returning ? sea : water;
    const caption = cut ? tr("Disconnected · no retry", "中途断流，不再切换")
      : done ? (diverted ? tr("Switched to backup", "已切换到备用节点") : tr("Delivered by primary", "主节点已送达"))
      : committed ? (diverted ? tr("Backup streaming", "备用节点输出中") : tr("Primary streaming", "主节点输出中"))
      : diverted ? tr("Trying the backup", "转向备用节点")
      : failed ? problem : tr("Waiting for first text", "等待首字");
    if ($("caption").textContent !== caption) $("caption").textContent = caption;

    // All three paths share a berth at each end. The 47/50 unit margins
    // leave room for the hull between the lighthouse and either pier.
    let path = out, fraction, facing = 1;
    if (returning) {
      path = diverted ? home : out;
      const limit = trace.id === "broken" ? fault : end;
      const progress = ease(Math.min(1, (ms - first) / (limit - first)));
      // A truncated answer never makes the complete trip back to the client.
      fraction = diverted ? progress : 1 - progress * (trace.id === "broken" ? 0.55 : 1);
      facing = -1;
    } else if (diverted) {
      path = bend;
      fraction = ease((ms - fallback) / (first - fallback));
      facing = fraction < 0.5 ? -1 : 1;
    } else {
      fraction = ease(Math.min(1, ms / (0.82 * Math.min(fault, first))));
    }
    const start = path === out ? 50 : 47;
    const finish = path === home ? 50 : 47;
    const point = path.getPointAtLength(start + fraction * (length.get(path) - start - finish));
    const bob = motion && !cut ? Math.sin(phase * Math.PI * 10) : 0;
    const boat = $("boat");
    boat.setAttribute("transform", "translate(" + point.x + " " + (point.y + bob * 1.7)
      + ") scale(" + facing + " 1) rotate(" + bob * 1.1 + ")");
    $("wake").style.opacity = motion && !done && !cut ? String(0.65 + bob * 0.25) : "0";
    $("breakMark").setAttribute("visibility", cut ? "visible" : "hidden");
    $("breakMark").setAttribute("transform", "translate(" + (point.x - 40) + " " + (point.y + 5) + ")");
    $("flock").setAttribute("transform", "translate(" + (motion ? Math.sin(phase * Math.PI * 2) * 12 : 0)
      + " " + (-bob * 1.7) + ")");
    $("beam").style.opacity = String(0.55 + bob * 0.26);
  };
}
