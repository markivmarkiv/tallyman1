/* Replay shim for the static demo site (GitHub Pages).
 *
 * The real live monitor gets its records from the running agent (Server-Sent Events at /api/events) and sends
 * Stop to /api/stop. On this static page there is no agent. This script feeds the unchanged monitor page from a
 * recorded audit trail instead (traces/audit-chain.jsonl of a real unattended run), keeping the original order and
 * timing with long waits shortened, and answers /api/status and /api/themes locally. It runs nothing.
 * Pressing Stop explains that this is a replay and offers the recorded kill-switch run, whose real stop events then
 * drive the monitor's stopped state.
 *
 * Query: ?trace=main|kill  ?speed=1..50  ?theme=studio|mac|ios|classic
 */
(function () {
  "use strict";
  var THEMES = ["studio", "mac", "ios", "classic"];
  var here = (location.pathname.split("/").pop() || "").replace(/\.html$/, "");
  if (THEMES.indexOf(here) < 0) here = "studio";
  var q = new URLSearchParams(location.search);
  var want = q.get("theme");
  if (want && THEMES.indexOf(want) >= 0 && want !== here) {
    q.delete("theme");
    location.replace(want + ".html" + (q.toString() ? "?" + q.toString() : ""));
    return;
  }
  var TRACE = q.get("trace") === "kill" ? "kill" : "main";
  var SPEED = Math.max(0.5, Math.min(50, Number(q.get("speed")) || (TRACE === "kill" ? 1 : 2)));
  var CAP = 5;    // seconds: a longer gap (the local model thinking) is shortened to this, then sped up
  var MIN = 0.2;  // seconds: events that landed milliseconds apart are spaced out so they can be followed
  var embedded = window.top !== window;
  var records = null, idx = 0, timer = null, paused = false, started = false, ended = false;
  var stopped = false, stopReason = "";
  var sources = [];

  function post(msg) { if (embedded) { try { window.parent.postMessage(Object.assign({source: "tallyman-replay"}, msg), "*"); } catch (e) { /* ignore */ } } }
  function jsonResponse(obj) { return new Response(JSON.stringify(obj), {headers: {"Content-Type": "application/json"}}); }

  var realFetch = window.fetch.bind(window);
  window.fetch = function (url, opts) {
    var u = String(url && url.url ? url.url : url);
    if (u.indexOf("/api/status") >= 0) return Promise.resolve(jsonResponse({stopped: stopped, reason: stopReason}));
    if (u.indexOf("/api/themes") >= 0) return Promise.resolve(jsonResponse({"default": "studio", themes: ["classic", "ios", "mac", "studio"]}));
    if (u.indexOf("/api/stop") >= 0) return Promise.resolve(jsonResponse({stopped: stopped, reason: stopReason}));
    return realFetch(url, opts);
  };

  function ReplaySource(url) {
    var self = this;
    this.url = url; this.readyState = 0; this.onopen = null; this.onmessage = null; this.onerror = null; this._l = {};
    sources.push(this);
    setTimeout(function () { self.readyState = 1; if (self.onopen) self.onopen({type: "open"}); start(); }, 60);
  }
  ReplaySource.CONNECTING = 0; ReplaySource.OPEN = 1; ReplaySource.CLOSED = 2;
  ReplaySource.prototype.addEventListener = function (t, f) { (this._l[t] = this._l[t] || []).push(f); };
  ReplaySource.prototype.removeEventListener = function (t, f) { this._l[t] = (this._l[t] || []).filter(function (g) { return g !== f; }); };
  ReplaySource.prototype.close = function () { this.readyState = 2; };
  ReplaySource.prototype._emit = function (type, data) {
    var ev = {type: type, data: JSON.stringify(data)};
    if (type === "message" && this.onmessage) this.onmessage(ev);
    (this._l[type] || []).forEach(function (f) { f(ev); });
  };
  window.EventSource = ReplaySource;
  function emit(type, data) { sources.forEach(function (s) { if (s.readyState === 1) s._emit(type, data); }); }

  function start() {
    if (started) return;
    started = true;
    realFetch(TRACE + ".json").then(function (r) { return r.json(); }).then(function (recs) {
      records = recs; idx = 0; post({event: "started", trace: TRACE, total: recs.length}); step();
    }).catch(function () { tag("Could not load the recorded run"); });
    setInterval(function () { emit("status", {stopped: stopped, reason: stopReason}); }, 2000);
  }
  function step() {
    timer = null;
    if (paused || !records) return;
    if (idx >= records.length) {
      if (!ended) { ended = true; tag("Replay finished · restart"); post({event: "ended", trace: TRACE}); }
      return;
    }
    var rec = records[idx++];
    emit("message", rec);
    if (rec.kind === "kill_switch") {
      stopped = true;
      stopReason = (rec.data && rec.data.reason) || "kill switch";
      emit("status", {stopped: true, reason: stopReason});
    }
    var next = records[idx];
    var gap = next ? Math.max(MIN, Math.min(CAP, next.ts - rec.ts)) / SPEED : 0;
    timer = setTimeout(step, gap * 1000);
  }
  function pause() { paused = true; if (timer) { clearTimeout(timer); timer = null; } }
  function resume() { if (!paused) return; paused = false; step(); }
  function go(params) {
    var p = new URLSearchParams(location.search);
    Object.keys(params).forEach(function (k) { p.set(k, params[k]); });
    location.href = here + ".html?" + p.toString();
  }

  // Stop: on this page there is no agent to stop. Say so, and offer the recorded real stop.
  document.addEventListener("click", function (e) {
    var t = e.target && e.target.closest ? e.target.closest("#stop") : null;
    if (!t) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!stopped) note();
  }, true);

  function note() {
    if (document.getElementById("replay-note")) return;
    pause();
    var css = "font:15px/1.5 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;";
    var btn = "cursor:pointer;border-radius:8px;padding:9px 14px;font:600 14px/1 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;";
    var d = document.createElement("div");
    d.id = "replay-note";
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-modal", "true");
    d.setAttribute("aria-labelledby", "replay-note-title");
    d.style.cssText = "position:fixed;inset:0;z-index:2147483646;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.5);" + css;
    d.innerHTML =
      '<div style="max-width:470px;margin:16px;background:#15171c;color:#e9ebef;border:1px solid #2c303a;border-radius:14px;padding:20px 22px;box-shadow:0 24px 70px rgba(0,0,0,.55)">' +
      '<div id="replay-note-title" style="font-weight:650;font-size:17px;margin-bottom:6px">This is a replay, so there is nothing to stop</div>' +
      '<div style="color:#aeb4c0">You are watching a real run recorded on 29 November 2026. On your own computer, Stop cancels the pending tool call, rolls back any unfinished write and keeps Tallyman stopped until <code style="background:#262a33;padding:1px 5px;border-radius:5px">tallyman resume</code>.</div>' +
      '<div style="display:flex;gap:8px;margin-top:16px;flex-wrap:wrap">' +
      '<button id="rn-kill" style="' + btn + 'background:#e5484d;color:#fff;border:0">Watch the recorded stop</button>' +
      '<button id="rn-back" style="' + btn + 'background:transparent;color:#e9ebef;border:1px solid #3a3f4b">Keep watching</button></div></div>';
    document.body.appendChild(d);
    document.getElementById("rn-kill").onclick = function () { post({event: "trace", trace: "kill"}); go({trace: "kill", speed: 1}); };
    document.getElementById("rn-back").onclick = function () { d.remove(); resume(); };
    document.getElementById("rn-back").focus();
    d.addEventListener("keydown", function (e) { if (e.key === "Escape") { d.remove(); resume(); } });
  }

  // A small label when the page is opened on its own (on the demo site the page around it says the same)
  var tagEl = null;
  function tag(text) {
    if (embedded) return;
    if (!tagEl) {
      tagEl = document.createElement("a");
      tagEl.href = "../";
      tagEl.style.cssText = "position:fixed;z-index:2147483645;" + (here === "ios" ? "top:10px;left:10px;" : "bottom:10px;left:50%;transform:translateX(-50%);") +
        "background:rgba(20,22,28,.88);color:#e9ebef;border:1px solid #3a3f4b;border-radius:999px;padding:4px 11px;" +
        "font:600 11.5px/1.3 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;text-decoration:none;letter-spacing:.2px";
      document.body.appendChild(tagEl);
    }
    tagEl.textContent = text;
    if (/restart/.test(text)) tagEl.href = here + ".html" + location.search;
  }
  document.addEventListener("DOMContentLoaded", function () {
    document.title = "Replay · " + document.title;
    tag(TRACE === "kill" ? "● Replay of a recorded run: the kill switch · not live" : "● Replay of a recorded run · not live · about this page");
  });
  window.addEventListener("message", function (e) {
    var m = e.data || {};
    if (m.target !== "tallyman-replay") return;
    if (m.cmd === "pause") pause();
    if (m.cmd === "resume") resume();
  });
})();
