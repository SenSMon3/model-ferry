"use strict";

// The overview stretches short handoffs so they are visible. The timeline always
// uses the captured timestamps, including when stepping backwards through a run.
function createHarbor(pauseTimeline) {
  const tr = locale.text;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const button = $("preview");
  const out = $("outbound"), bend = $("diversion"), home = $("inbound");
  const water = "#aac8bf", sea = "#08796a", rust = "#ba4e2c", ink = "#234d59";
  let trace, end, failure, first, loss;
  const loopMs = 8200;
  let frame = 0, progress = 0, started = 0;
  let mode = "idle", lastTime = 0, lastPhase = 0;

  function dock(name, state, color) {
    const label = $(name + "State");
    if (label.textContent === state) return;
    label.textContent = state;
    $(name + "Pier").style.color = color;
  }

  function draw(t, phase) {
    lastTime = t;
    lastPhase = phase;
    const alternate = trace.route === "backup";
    const missed = t >= failure;
    const returning = t >= first;
    const lost = t >= loss;
    const done = t >= end;
    const reroute = alternate && missed;
    const active = lost ? tr("Cut short", "已中断") : done ? tr("Done", "完成")
      : returning ? tr("Streaming", "输出中") : tr("Waiting", "等待中");
    const fail = trace.id === "invalid" ? tr("Bad frame", "坏帧") : tr("Timed out", "超时");
    const color = lost ? rust : returning ? sea : ink;
    dock("primary", reroute ? fail : active, reroute ? rust : color);
    dock("backup", reroute ? active : tr("Standby", "待命"), reroute ? color : "#657b7b");
    out.style.stroke = reroute || lost ? rust : color;
    bend.style.stroke = reroute ? sea : water;
    home.style.stroke = alternate && returning ? sea : water;

    const source = alternate ? "备用节点" : "主节点";
    const caption = lost ? tr("Cut short. No retry.", "中途断流，停止重试")
      : done ? tr("Answer from " + trace.route, source + "已完成响应")
      : returning ? tr("Streaming from " + trace.route, source + "正在输出")
      : reroute ? tr("Trying the backup", "转向备用节点")
      : tr("Waiting for the first token", "等待第一个 token");
    if ($("caption").textContent !== caption) $("caption").textContent = caption;

    const clamp = x => Math.max(0, Math.min(1, x));
    const ease = x => x * x * (3 - 2 * x);
    let path = out, fraction = 0, facing = 1;
    if (returning) {
      path = alternate ? home : out;
      const distance = ease(clamp((t - first) / (end - first || 1)));
      fraction = alternate ? distance : 1 - distance;
      facing = -1;
    } else if (reroute) {
      path = bend;
      fraction = ease(clamp((t - failure) / (first - failure || 1)));
      facing = fraction < 0.5 ? -1 : 1;
    } else {
      fraction = ease(clamp(t / (0.78 * Math.min(failure, first) || 1)));
    }
    const length = path.getTotalLength();
    const inset = path === bend ? 47 : 52;
    const point = path.getPointAtLength(inset + fraction * (length - 2 * inset));
    const bob = reduced.matches ? 0 : Math.sin(phase * Math.PI * 12);
    $("boat").setAttribute("transform",
      "translate(" + point.x + " " + (point.y + bob * 2) + ") scale(" + facing + " 1) rotate(" + bob + ")");
    $("flock").setAttribute("transform", "translate(" + (reduced.matches ? 0 : Math.sin(phase * 2 * Math.PI) * 11) + " " + (-bob * 1.6) + ")");
  }

  function previewTime(x) {
    // Keep the detour visible even when the backup replies in milliseconds.
    if (trace.route === "backup") {
      if (x < 0.37) return failure * x / 0.37;
      if (x < 0.56) return failure + (first - failure) * (x - 0.37) / 0.19;
    } else if (x < 0.4) return first * x / 0.4;
    const turn = trace.route === "backup" ? 0.56 : 0.4;
    return x >= 0.82 ? end : first + (end - first) * (x - turn) / (0.82 - turn);
  }

  function tick(now) {
    progress = (Math.max(0, now - started) % loopMs) / loopMs;
    draw(previewTime(progress), progress);
    frame = requestAnimationFrame(tick);
  }

  function setMode(next) {
    cancelAnimationFrame(frame);
    mode = next;
    const playing = next === "loop";
    const label = playing ? tr("Pause route preview", "暂停路由预览")
      : next === "paused" ? tr("Resume route preview", "继续路由预览") : tr("Loop route preview", "循环预览路由");
    $("source").textContent = next === "synced" ? tr("Timeline", "时间线") : tr("Preview", "预览");
    button.setAttribute("aria-label", label);
    button.title = label;
    $("previewGlyph").setAttribute("d", playing ? "M3 2h3v10H3zm5 0h3v10H8z" : "M3 1l10 6-10 6Z");
    if (playing && !document.hidden) {
      started = performance.now() - progress * loopMs;
      frame = requestAnimationFrame(tick);
    }
  }

  button.addEventListener("click", () => {
    if (mode === "loop") setMode("paused");
    else {
      pauseTimeline();
      if (mode !== "paused") progress = 0;
      setMode("loop");
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (mode === "loop") setMode("loop");
  });
  reduced.addEventListener("change", () => {
    if (reduced.matches && mode === "loop") {
      setMode("idle");
      draw(end, 1);
    }
  });

  return {
    load(recording) {
      trace = recording;
      end = trace.events.at(-1).ms;
      first = trace.events.find(e => e.lane === "client" && e.kind === "token").ms;
      const primaryFault = trace.events.find(e => e.lane === "primary" && ["bad", "close"].includes(e.kind));
      // Cancellation can reach the first server after the next request has opened.
      const fallback = trace.events.find(e => e.lane === "backup" && e.kind === "open");
      failure = Math.min(primaryFault?.ms ?? Infinity, fallback?.ms ?? Infinity);
      loss = trace.events.find(e => e.lane === "client" && e.kind === "error")?.ms ?? Infinity;
      progress = 0;
      const loop = !reduced.matches && mode !== "paused";
      setMode(loop ? "loop" : mode === "paused" ? "paused" : "idle");
      draw(loop ? 0 : end, 0);
    },
    refresh() {
      setMode(mode);
      draw(lastTime, lastPhase);
    },
    scrub(ms) {
      if (mode !== "synced") setMode("synced");
      draw(ms, ms / end);
    }
  };
}
