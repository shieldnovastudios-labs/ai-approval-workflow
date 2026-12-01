/* Review dashboard. Vanilla JS, no build step.
 * Live mode talks to the FastAPI server. Demo mode (?demo=1, or the static GitHub Pages copy)
 * loads static/demo-data.json and simulates approve/reject in the browser only. */
(function () {
  "use strict";

  var params = new URLSearchParams(location.search);
  var DEMO = window.DEMO_ONLY === true || params.get("demo") === "1";
  if (params.get("theme")) document.documentElement.setAttribute("data-theme", params.get("theme"));

  var TABS = [
    { id: "pending", label: "Pending", match: ["pending"] },
    { id: "awaiting_manager", label: "Awaiting manager", match: ["awaiting_manager"] },
    { id: "done", label: "Done", match: ["done", "done_with_errors"] },
    { id: "rejected", label: "Rejected", match: ["rejected"] },
    { id: "failed", label: "No suggestion", match: ["suggestion_failed"] },
    { id: "corrections", label: "What reviewers changed", match: null },
  ];
  var STATUS_LABEL = {
    suggesting: "Getting suggestion", pending: "Waiting for review", awaiting_manager: "Waiting for manager",
    executing: "Running", done: "Approved and done", done_with_errors: "Approved, with errors",
    rejected: "Rejected", suggestion_failed: "No AI suggestion",
  };
  var ACTION_LABEL = {
    dispatch_vendor: "Dispatch vendor", request_second_quote: "Request a second quote",
    forward_to_manager: "Forward to manager", reply_only: "Reply only", no_action: "No action",
  };
  var SOURCE_LABEL = {
    tenant_email: "Tenant email", maintenance_request: "Maintenance request", vendor_quote: "Vendor quote",
    internal_note: "Internal note", other: "Other",
  };

  var state = { items: [], selected: null, tab: "pending", config: { spending_limit: 1000, vendors: [] }, demo: null };

  // ---------- helpers ----------
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function money(n) { return n == null ? null : "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 2 }); }
  function when(ts) {
    if (!ts) return "";
    var d = new Date(ts);
    return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function nowIso() { return new Date().toISOString().replace(/\.\d+Z$/, "Z"); }
  function reviewer() { return $("reviewer").value.trim(); }
  function role() { return $("role").value; }
  function Err(msg, code) { var e = new Error(msg); e.code = code; return e; }

  // ---------- API (live) ----------
  function http(method, url, body) {
    return fetch(url, {
      method: method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) throw Err(typeof data.detail === "string" ? data.detail : "Request failed (" + r.status + ")", r.status);
        return data;
      });
    });
  }

  var live = {
    load: function () {
      return Promise.all([http("GET", "config"), http("GET", "items")]).then(function (res) {
        state.config = res[0]; state.items = res[1];
      });
    },
    get: function (id) { return http("GET", "items/" + id); },
    approve: function (id, edits) { return http("POST", "items/" + id + "/approve", { reviewer: reviewer(), role: role(), edits: edits }); },
    reject: function (id, reason) { return http("POST", "items/" + id + "/reject", { reviewer: reviewer(), role: role(), reason: reason }); },
    submit: function (data) { data.submitted_by = reviewer() || "staff"; return http("POST", "items", data); },
    corrections: function () { return http("GET", "corrections"); },
    exportCsv: function () { location.href = "audit.csv"; },
  };

  // ---------- API (demo: same rules, in the browser) ----------
  function demoFind(id) {
    var it = state.items.find(function (x) { return x.id === id; });
    if (!it) throw Err("Item not found.", 404);
    return it;
  }
  function demoLog(it, event, actor, roleName, details) {
    it.audit.push({ item_id: it.id, ts: nowIso(), event: event, actor: actor, role: roleName, details: details || {} });
  }
  function hasVendor(name) {
    return state.config.vendors.some(function (v) { return v.toLowerCase() === String(name || "").trim().toLowerCase(); });
  }
  function applyEdits(it, base, edits) {
    var final = clone(base);
    if (!("reply_to" in final)) final.reply_to = it.sender_email;
    var targets = {
      reply_to: [final, "reply_to"], reply_subject: [final.draft_reply, "subject"], reply_body: [final.draft_reply, "body"],
      action_type: [final.proposed_action, "type"], vendor: [final.proposed_action, "vendor"],
      action_description: [final.proposed_action, "description"], estimated_cost: [final, "estimated_cost"],
    };
    var changes = {};
    Object.keys(edits || {}).forEach(function (k) {
      var v = edits[k], t = targets[k];
      if (typeof v === "string") v = v.trim();
      if ((k === "vendor" || k === "reply_to") && v === "") v = null;
      if (k === "estimated_cost" && v !== null) {
        v = Number(v);
        if (isNaN(v) || v < 0) throw Err("Cost must be a positive number.", 400);
      }
      if (["reply_subject", "reply_body", "action_description"].indexOf(k) >= 0 && !v) throw Err(k + " cannot be empty.", 400);
      if (t[0][t[1]] !== v) {
        changes[k] = { before: t[0][t[1]], after: v };
        if (k === "reply_body") changes[k].diff = lineDiff(t[0][t[1]] || "", v || "");
        t[0][t[1]] = v;
      }
    });
    return { final: final, changes: changes };
  }
  function lineDiff(a, b) {
    // Small line diff for the demo (the server uses Python's difflib).
    var A = a.split("\n"), B = b.split("\n"), out = ["--- ai_draft", "+++ approved"];
    A.forEach(function (l) { if (B.indexOf(l) < 0) out.push("-" + l); });
    B.forEach(function (l) { if (A.indexOf(l) < 0) out.push("+" + l); });
    return out.join("\n");
  }
  var demo = {
    load: function () {
      return fetch("static/demo-data.json").then(function (r) { return r.json(); }).then(function (d) {
        state.config = d.config; state.items = d.items;
      });
    },
    get: function (id) { return Promise.resolve(demoFind(id)); },
    approve: function (id, edits) {
      return new Promise(function (resolve) {
        var it = demoFind(id), who = reviewer(), r = role(), stage, base;
        if (!who) throw Err("Reviewer name is required.", 400);
        if (it.status === "pending") { stage = "first"; base = it.suggestion; }
        else if (it.status === "awaiting_manager") {
          stage = "manager"; base = it.final;
          if (r !== "manager") throw Err("This item is above the spending limit and needs a manager's approval.", 403);
          if ((it.approvals[0] || {}).by.toLowerCase() === who.toLowerCase()) throw Err("The second approval must come from a different person.", 403);
        } else throw Err("This item cannot be approved (status: " + it.status + "). Nothing was done.", 409);
        var res = applyEdits(it, base, edits), final = res.final;
        if (final.proposed_action.type === "dispatch_vendor" && !hasVendor(final.proposed_action.vendor)) {
          throw Err("Choose a vendor from the approved vendor list before approving.", 400);
        }
        var limit = state.config.spending_limit;
        var above = [it.suggestion.estimated_cost, final.estimated_cost].some(function (c) { return c != null && c > limit; });
        if (Object.keys(res.changes).length) demoLog(it, "edited", who, r, { changes: res.changes });
        it.approvals = it.approvals.concat([{ by: who, role: r, at: nowIso() }]);
        it.final = final;
        if (stage === "first" && above) {
          it.status = "awaiting_manager"; it.needs_manager = true;
          demoLog(it, "approved_awaiting_manager", who, r, { estimated_cost: final.estimated_cost, spending_limit: limit });
        } else {
          demoLog(it, "approved", who, r, { stage: stage });
          var skip = { status: "skipped", reason: "Sample mode: nothing was written, sent or posted." };
          it.result = { email: skip, webhook: skip };
          it.status = "done";
          demoLog(it, "executed", "system", null, it.result);
        }
        resolve(it);
      });
    },
    reject: function (id, reason) {
      return new Promise(function (resolve) {
        var it = demoFind(id);
        if (!reviewer()) throw Err("Reviewer name is required.", 400);
        if ((reason || "").trim().length < 3) throw Err("Please give a reason for rejecting. It helps the AI learn.", 400);
        if (["pending", "awaiting_manager", "suggestion_failed"].indexOf(it.status) < 0) throw Err("This item cannot be rejected (status: " + it.status + ").", 409);
        it.status = "rejected";
        demoLog(it, "rejected", reviewer(), role(), { reason: reason.trim() });
        resolve(it);
      });
    },
    submit: function () { return Promise.reject(Err("Sample mode: submitting a new item calls the Claude API, so it only works on a running server with an API key.", 400)); },
    corrections: function () {
      var out = [];
      state.items.forEach(function (it) {
        it.audit.forEach(function (e) {
          if (e.event !== "edited" && e.event !== "rejected") return;
          var c = { item_id: it.id, when: e.ts, reviewer: e.actor, item_excerpt: it.body.slice(0, 300),
            ai_suggested: it.suggestion ? { priority: it.suggestion.priority, action: it.suggestion.proposed_action.type, action_description: it.suggestion.proposed_action.description } : null };
          if (e.event === "rejected") c.reviewer_rejected_because = e.details.reason;
          else c.reviewer_changed = e.details.changes;
          out.push(c);
        });
      });
      out.sort(function (a, b) { return a.when < b.when ? 1 : -1; });
      return Promise.resolve(out);
    },
    exportCsv: function () {
      var rows = [["item_id", "timestamp_utc", "event", "actor", "role", "details"]];
      state.items.slice().sort(function (a, b) { return a.id - b.id; }).forEach(function (it) {
        it.audit.forEach(function (e) { rows.push([e.item_id, e.ts, e.event, e.actor || "", e.role || "", JSON.stringify(e.details)]); });
      });
      var csv = rows.map(function (r) { return r.map(function (c) { return '"' + String(c).replace(/"/g, '""') + '"'; }).join(","); }).join("\r\n");
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = "audit-log-sample.csv"; a.click();
    },
  };

  var api = DEMO ? demo : live;

  // ---------- rendering ----------
  function tabItems(tabId) {
    var tab = TABS.find(function (t) { return t.id === tabId; });
    if (!tab || !tab.match) return [];
    return state.items.filter(function (it) { return tab.match.indexOf(it.status) >= 0; });
  }

  function renderTabs() {
    $("tabs").innerHTML = TABS.map(function (t) {
      var n = t.match ? tabItems(t.id).length : null;
      if (t.id === "failed" && !n) return "";
      return '<button class="tab" type="button" data-tab="' + t.id + '" aria-pressed="' + (state.tab === t.id) + '">' +
        esc(t.label) + (n != null ? ' <span class="count">' + n + "</span>" : "") + "</button>";
    }).join("");
  }

  function flags(it) {
    var s = it.suggestion, out = [];
    if (!s) return '<span class="flag bad">No suggestion</span>';
    if (s.injection_suspected) out.push('<span class="flag bad">Injection flagged</span>');
    if (it.needs_manager || (s.estimated_cost != null && s.estimated_cost > state.config.spending_limit)) out.push('<span class="flag warn">Over ' + money(state.config.spending_limit) + "</span>");
    if (s.confidence === "low") out.push('<span class="flag warn">Low confidence</span>');
    if (s.language && s.language !== "en") out.push('<span class="flag">' + esc(s.language.toUpperCase()) + "</span>");
    return out.join("");
  }

  function renderList() {
    var list = $("list");
    if (state.tab === "corrections") {
      list.innerHTML = '<li class="empty">Edits and rejections are listed on the right. The most recent ones are sent to Claude as examples with each new item.</li>';
      return;
    }
    var items = tabItems(state.tab);
    if (!items.length) { list.innerHTML = '<li class="empty">Nothing here.</li>'; return; }
    list.innerHTML = items.map(function (it) {
      var s = it.suggestion;
      var pri = s ? '<span class="pill p-' + s.priority + '">' + s.priority + "</span>" : "";
      var title = s ? s.summary : (it.subject || it.body.slice(0, 80));
      return '<li><button class="card" type="button" data-id="' + it.id + '" aria-current="' + (state.selected === it.id) + '">' +
        '<div class="card-top">' + pri + flags(it) + "</div>" +
        '<div class="card-title">' + esc(title) + "</div>" +
        '<div class="card-meta">#' + it.id + " &middot; " + esc(it.sender_name || it.sender_email || "Unknown sender") +
        " &middot; " + esc(SOURCE_LABEL[it.source] || it.source) + " &middot; " + esc(when(it.created_at)) + "</div>" +
        "</button></li>";
    }).join("");
  }

  function fact(k, v, none) {
    return '<div class="fact"><div class="k">' + esc(k) + '</div><div class="v' + (v == null || v === "" ? " none" : "") + '">' +
      esc(v == null || v === "" ? none || "None" : v) + "</div></div>";
  }

  function renderDetail() {
    var el = $("detail");
    if (state.tab === "corrections") return renderCorrections();
    var it = state.items.find(function (x) { return x.id === state.selected; });
    if (!it) { el.innerHTML = '<div class="col muted">Select an item to review.</div>'; return; }
    var s = it.suggestion, editable = it.status === "pending" || it.status === "awaiting_manager";
    var base = it.status === "awaiting_manager" || !editable ? (it.final || s) : s;
    var html = '<div class="detail-head"><div><h1>' + esc(s ? s.summary : (it.subject || "Item #" + it.id)) + "</h1>" +
      '<div class="muted small">#' + it.id + " &middot; " + esc(STATUS_LABEL[it.status] || it.status) + " &middot; submitted by " + esc(it.submitted_by) + " &middot; " + esc(when(it.created_at)) + "</div></div>" +
      (s ? '<span class="pill p-' + s.priority + '">' + s.priority + "</span>" : "") + "</div>";

    html += '<div class="detail-body"><div class="col">';
    html += "<h3>Original item</h3>";
    html += '<div class="original-meta">From: ' + esc(it.sender_name || "") + (it.sender_email ? " &lt;" + esc(it.sender_email) + "&gt;" : "") +
      (it.subject ? "<br>Subject: " + esc(it.subject) : "") + "</div>";
    html += '<div class="original">' + esc(it.body) + "</div>";
    html += "<h3>Audit log</h3></div>";

    html += '<div class="col">';
    if (!s) {
      html += '<div class="box bad"><strong>No AI suggestion</strong>' + esc(it.error || "") + "</div>" +
        '<p class="muted small">Handle this item by hand, then reject it here with a note so the log is complete.</p>';
    } else {
      html += "<h3>AI suggestion</h3>";
      html += '<div class="rule"><span class="rid">' + esc(s.rule_id) + "</span>&ldquo;" + esc(s.rule_quote) + '&rdquo;<div class="reason">' + esc(s.priority_reason) + "</div></div>";
      html += '<div class="facts">' +
        fact("Category", s.category.replace(/_/g, " ")) +
        fact("Confidence", s.confidence) +
        fact("Cost", money(base.estimated_cost), "Not stated in item") +
        "</div>";
      if (s.cost_quote) html += '<div class="muted small" style="margin-top:6px">Cost copied from the item: &ldquo;' + esc(s.cost_quote) + "&rdquo;</div>";
      if (s.injection_suspected) html += '<div class="box bad"><strong>Possible prompt injection</strong>' + esc(s.injection_note || "") + "</div>";
      if (s.questions_for_reviewer && s.questions_for_reviewer.length) {
        html += '<div class="box warn"><strong>Questions for you</strong><ul>' + s.questions_for_reviewer.map(function (q) { return "<li>" + esc(q) + "</li>"; }).join("") + "</ul></div>";
      }
      var otherWarnings = (s.warnings || []).filter(function (w) { return w.indexOf("prompt injection") < 0; });
      if (otherWarnings.length) html += '<div class="box warn"><strong>Checks</strong><ul>' + otherWarnings.map(function (w) { return "<li>" + esc(w) + "</li>"; }).join("") + "</ul></div>";
      if (it.status === "pending" && base.estimated_cost != null && base.estimated_cost > state.config.spending_limit) {
        html += '<div class="box info"><strong>Above the ' + money(state.config.spending_limit) + ' spending limit</strong>After your approval, a different person with the manager role must also approve. Nothing happens until then.</div>';
      }
      if (it.status === "awaiting_manager") {
        var a = it.approvals[0] || {};
        html += '<div class="box info"><strong>First approval done</strong>Approved by ' + esc(a.by) + " (" + esc(a.role) + "). Above the " + money(state.config.spending_limit) + " limit, so a different person with the manager role must approve before anything happens.</div>";
      }

      var ro = editable ? "" : " readonly";
      var dis = editable ? "" : " disabled";
      var pa = base.proposed_action;
      html += '<h3>Proposed action <span class="edited-note" id="edited-note" hidden>&middot; edited</span></h3>';
      html += '<div class="grid2"><label>Action<select id="f-action_type"' + dis + ">" +
        Object.keys(ACTION_LABEL).map(function (k) { return '<option value="' + k + '"' + (pa.type === k ? " selected" : "") + ">" + ACTION_LABEL[k] + "</option>"; }).join("") +
        "</select></label>";
      html += '<label>Vendor<select id="f-vendor"' + dis + '><option value="">(none)</option>' +
        state.config.vendors.map(function (v) { return '<option' + (pa.vendor === v ? " selected" : "") + ">" + esc(v) + "</option>"; }).join("") +
        (pa.vendor && !hasVendor(pa.vendor) ? '<option selected value="' + esc(pa.vendor) + '">' + esc(pa.vendor) + " (not approved)</option>" : "") +
        "</select></label></div>";
      html += '<label>What will be done<textarea id="f-action_description" rows="2"' + ro + ">" + esc(pa.description) + "</textarea></label>";
      html += '<h3>Draft reply</h3>';
      html += '<div class="grid2"><label>To<input id="f-reply_to" type="email" value="' + esc(base.reply_to !== undefined ? base.reply_to || "" : it.sender_email || "") + '"' + ro + "></label>" +
        '<label>Cost (USD)<input id="f-estimated_cost" type="number" min="0" step="0.01" value="' + (base.estimated_cost == null ? "" : base.estimated_cost) + '" placeholder="Not stated"' + ro + "></label></div>";
      html += '<label>Subject<input id="f-reply_subject" type="text" value="' + esc(base.draft_reply.subject) + '"' + ro + "></label>";
      html += '<label>Message<textarea id="f-reply_body" rows="9"' + ro + ">" + esc(base.draft_reply.body) + "</textarea></label>";

      if (it.status === "rejected") {
        var rej = it.audit.filter(function (e) { return e.event === "rejected"; }).pop();
        if (rej) html += '<div class="box bad"><strong>Rejected by ' + esc(rej.actor) + "</strong>" + esc(rej.details.reason) + "</div>";
      }
      if (it.result) {
        html += '<div class="box ' + (it.status === "done" ? "ok" : "bad") + '"><strong>What happened after approval</strong><ul>' +
          "<li>Email: " + esc(resultText(it.result.email)) + "</li><li>Webhook: " + esc(resultText(it.result.webhook)) + "</li></ul></div>";
      }
    }
    html += "</div></div>";

    if (editable || it.status === "suggestion_failed") {
      var limit = state.config.spending_limit;
      var label = it.status === "awaiting_manager" ? "Manager approval &amp; send" : "Approve &amp; send";
      if (it.status === "pending" && s && s.estimated_cost != null && s.estimated_cost > limit) label = "Approve (manager next)";
      html += '<div class="decide">' +
        (s ? '<button class="btn primary" id="approve" type="button" data-label="' + label + '">' + label + "</button>" : "") +
        '<button class="btn danger" id="reject-open" type="button">Reject&hellip;</button>' +
        '<span class="spacer"></span><span class="hint">' + (s ? "Nothing is sent until you approve. Your edits are saved in the audit log." : "") + "</span>" +
        '<div class="reject-row" id="reject-row" hidden><input id="reject-reason" type="text" placeholder="Why? (required, shown to the AI as a correction)">' +
        '<button class="btn danger" id="reject" type="button">Reject</button></div>' +
        '<p class="error" id="action-error" hidden></p></div>';
    }

    el.innerHTML = html;
    // audit timeline goes under "Audit log" in the left column
    var cols = el.querySelectorAll(".col");
    cols[0].insertAdjacentHTML("beforeend", '<ul class="timeline" style="padding:0">' + (it.audit || []).map(renderEvent).join("") + "</ul>");
    if (editable) bindEditor(it, base);
    if (editable || it.status === "suggestion_failed") bindDecide(it);
  }

  function resultText(r) {
    if (!r) return "";
    if (r.status === "written") return "written to " + r.file.split("/").pop() + (r.smtp && r.smtp !== "off" ? ", SMTP " + r.smtp : " (SMTP off)");
    if (r.status === "posted") return "posted (HTTP " + r.http_status + ")";
    if (r.status === "skipped") return "skipped: " + r.reason;
    return r.status + (r.error ? ": " + r.error : "") + (r.smtp ? " (SMTP " + r.smtp + ")" : "");
  }

  var EVENT_LABEL = {
    submitted: "Submitted", suggested: "AI suggestion ready", suggestion_failed: "AI suggestion failed", edited: "Edited",
    approved_awaiting_manager: "Approved, waiting for manager", approved: "Approved", executed: "Actions run", rejected: "Rejected",
  };
  function renderEvent(e) {
    var who = e.actor ? " by " + esc(e.actor) + (e.role ? " (" + esc(e.role) + ")" : "") : "";
    if (e.event === "suggested") who = "";
    var d = "";
    if (e.event === "suggested") d = "Model: " + esc(e.details.model) + " &middot; " + esc(e.details.priority) + " (" + esc(e.details.rule_id) + ") &middot; " + esc(ACTION_LABEL[e.details.action] || e.details.action) +
      (e.details.corrections_used ? " &middot; used " + e.details.corrections_used + " reviewer corrections" : "");
    if (e.event === "rejected") d = "&ldquo;" + esc(e.details.reason) + "&rdquo;";
    if (e.event === "suggestion_failed") d = esc(e.details.error);
    if (e.event === "approved_awaiting_manager") d = "Cost " + esc(money(e.details.estimated_cost)) + " is above the " + esc(money(e.details.spending_limit)) + " limit.";
    if (e.event === "executed") d = "Email: " + esc(resultText(e.details.email)) + "\nWebhook: " + esc(resultText(e.details.webhook));
    if (e.event === "edited") d = renderChanges(e.details.changes);
    return '<li class="e-' + esc(e.event) + '"><span class="ev">' + esc(EVENT_LABEL[e.event] || e.event) + "</span>" + who +
      '<span class="ts">' + esc(when(e.ts)) + "</span>" + (d ? '<div class="d">' + d + "</div>" : "") + "</li>";
  }
  function renderChanges(changes) {
    return Object.keys(changes || {}).map(function (k) {
      var c = changes[k];
      if (c.diff) {
        var lines = c.diff.split("\n").filter(function (l) { return l && l.indexOf("---") !== 0 && l.indexOf("+++") !== 0 && l.indexOf("@@") !== 0; });
        return esc(k.replace(/_/g, " ")) + ':<div class="diff">' + lines.map(function (l) {
          var cls = l[0] === "+" ? "add" : l[0] === "-" ? "del" : "";
          return '<span class="' + cls + '">' + esc(l.slice(1).replace(/\n$/, "")) + "</span>";
        }).join("\n") + "</div>";
      }
      return esc(k.replace(/_/g, " ")) + ": " + esc(c.before == null ? "(empty)" : c.before) + " &rarr; " + esc(c.after == null ? "(empty)" : c.after);
    }).join("<br>");
  }

  function readEdits(it, base) {
    var edits = {};
    var orig = {
      action_type: base.proposed_action.type, vendor: base.proposed_action.vendor || "",
      action_description: base.proposed_action.description, reply_to: (base.reply_to !== undefined ? base.reply_to : it.sender_email) || "",
      estimated_cost: base.estimated_cost == null ? "" : String(base.estimated_cost),
      reply_subject: base.draft_reply.subject, reply_body: base.draft_reply.body,
    };
    Object.keys(orig).forEach(function (k) {
      var v = $("f-" + k).value;
      if (k === "estimated_cost" && v !== "" && Number(v) === Number(orig[k])) return;
      if (v.trim() !== String(orig[k]).trim()) edits[k] = k === "estimated_cost" ? (v === "" ? null : Number(v)) : v;
    });
    return edits;
  }
  function bindEditor(it, base) {
    var update = function () {
      var n = Object.keys(readEdits(it, base)).length;
      $("edited-note").hidden = !n;
      var b = $("approve");
      if (b) b.innerHTML = n ? "Approve edited version" : b.getAttribute("data-label");
    };
    ["action_type", "vendor", "action_description", "reply_to", "estimated_cost", "reply_subject", "reply_body"].forEach(function (k) {
      $("f-" + k).addEventListener("input", update);
    });
  }
  function showError(msg) { var e = $("action-error"); e.textContent = msg; e.hidden = false; }
  function bindDecide(it) {
    var s = it.suggestion;
    var base = it.status === "awaiting_manager" ? it.final : s;
    if ($("approve")) $("approve").addEventListener("click", function () {
      var b = this; b.disabled = true;
      Promise.resolve().then(function () { return api.approve(it.id, readEdits(it, base)); })
        .then(replaceItem).catch(function (e) { b.disabled = false; showError(e.message); });
    });
    $("reject-open").addEventListener("click", function () { $("reject-row").hidden = false; $("reject-reason").focus(); });
    $("reject").addEventListener("click", function () {
      var b = this; b.disabled = true;
      Promise.resolve().then(function () { return api.reject(it.id, $("reject-reason").value); })
        .then(replaceItem).catch(function (e) { b.disabled = false; showError(e.message); });
    });
  }
  function replaceItem(updated) {
    var i = state.items.findIndex(function (x) { return x.id === updated.id; });
    if (i >= 0) state.items[i] = updated; else state.items.unshift(updated);
    state.selected = updated.id;
    renderAll();
  }

  function renderCorrections() {
    var el = $("detail");
    el.innerHTML = '<div class="detail-head"><div><h1>What reviewers changed</h1><div class="muted small">Edits and rejections, newest first. The latest ' +
      "few are added to the prompt for new items so the suggestions follow your team's preferences. The playbook rules still come first.</div></div></div>" +
      '<div class="corr" id="corr"><div class="muted">Loading&hellip;</div></div>';
    api.corrections().then(function (list) {
      $("corr").innerHTML = list.length ? list.map(function (c) {
        var body = c.reviewer_rejected_because != null
          ? '<div class="box bad"><strong>Rejected</strong>' + esc(c.reviewer_rejected_because) + "</div>"
          : '<div class="d">' + renderChanges(c.reviewer_changed) + "</div>";
        return '<div class="corr-item"><div><strong>#' + c.item_id + "</strong> &middot; " + esc(c.reviewer) + ' <span class="muted small">' + esc(when(c.when)) + "</span></div>" +
          '<div class="excerpt">' + esc(c.item_excerpt) + "</div>" +
          (c.ai_suggested ? '<div class="small muted">AI suggested: ' + esc(c.ai_suggested.priority) + ", " + esc(ACTION_LABEL[c.ai_suggested.action] || c.ai_suggested.action) + "</div>" : "") +
          body + "</div>";
      }).join("") : '<div class="empty">No edits or rejections yet.</div>';
    });
  }

  function renderAll() {
    renderTabs(); renderList(); renderDetail();
  }

  function pickDefault() {
    var items = tabItems(state.tab);
    if (!items.some(function (x) { return x.id === state.selected; })) state.selected = items.length ? items[0].id : null;
  }

  // ---------- events ----------
  $("tabs").addEventListener("click", function (e) {
    var b = e.target.closest("[data-tab]"); if (!b) return;
    state.tab = b.getAttribute("data-tab"); pickDefault(); renderAll();
  });
  $("list").addEventListener("click", function (e) {
    var b = e.target.closest("[data-id]"); if (!b) return;
    state.selected = Number(b.getAttribute("data-id"));
    api.get(state.selected).then(replaceItem);
  });
  $("export").addEventListener("click", function () { api.exportCsv(); });
  $("new-item").addEventListener("click", function () { $("new-error").hidden = true; $("new-dialog").showModal(); });
  $("new-form").addEventListener("submit", function (e) {
    if (e.submitter && e.submitter.value === "cancel") return;
    e.preventDefault();
    var fd = new FormData(this), data = {};
    fd.forEach(function (v, k) { data[k] = String(v).trim() || null; });
    var btn = $("new-submit"); btn.disabled = true; btn.textContent = "Asking Claude…";
    var form = this;
    api.submit(data).then(function (item) {
      form.reset(); $("new-dialog").close();
      state.tab = item.status === "suggestion_failed" ? "failed" : "pending";
      replaceItem(item);
    }).catch(function (err) {
      var p = $("new-error"); p.textContent = err.message; p.hidden = false;
    }).then(function () { btn.disabled = false; btn.textContent = "Get AI suggestion"; });
  });

  // ---------- start ----------
  if (DEMO) { $("demo-banner").hidden = false; document.title = "Review Queue (sample data)"; }
  api.load().then(function () {
    if (params.get("tab")) state.tab = params.get("tab");
    if (params.get("item")) state.selected = Number(params.get("item"));
    pickDefault(); renderAll();
  }).catch(function (e) {
    $("detail").innerHTML = '<div class="col"><p class="error">Could not load the queue: ' + esc(e.message) + "</p></div>";
  });
})();
