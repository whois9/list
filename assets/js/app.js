/**
 * Whois9 — landing page app: stats, search, RDAP result rendering.
 * All dynamic values are inserted via textContent (no HTML interpolation).
 */

import { loadRegistry, normalizeInput, findSuffix, queryDomain,
         describeStatus, EVENT_LABELS, ROLE_LABELS, vcardName, entityEmails }
  from "./rdap.js?v=6";

/* ---------------- tiny DOM helpers ---------------- */

const $ = (sel) => document.querySelector(sel);

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return String(iso);
  return d.toISOString().replace("T", " ").replace(".000Z", " UTC").replace("Z", " UTC");
}

/* ---------------- stats & categories ---------------- */

async function fillStats() {
  if (!$("#stat-total")) return; // minimal home page has no stats strip
  try {
    const reg = await loadRegistry();
    const s = reg.stats;
    animateNum($("#stat-total"), s.total);
    animateNum($("#stat-rdap"), s.with_rdap);
    animateNum($("#stat-iana"), s.iana);

    let gtld = 0, cctld = 0, ccsld = 0, none = 0;
    for (const e of Object.values(reg.suffixes)) {
      if (!e.rdap || !e.rdap.length) none++;
      if (e.type === "gTLD") gtld++;
      else if (e.type === "ccTLD") cctld++;
      else ccsld++;
    }
    $("#cat-gtld").textContent = `${gtld.toLocaleString()} indexed`;
    $("#cat-cctld").textContent = `${cctld.toLocaleString()} indexed`;
    $("#cat-ccsld").textContent = `${ccsld.toLocaleString()} indexed`;
    $("#cat-none").textContent = `${none.toLocaleString()} awaiting RDAP`;
  } catch {
    $("#stat-total").textContent = "?";
    $("#stat-total").classList.remove("loading");
  }
}

function animateNum(node, target) {
  node.classList.remove("loading");
  const dur = 700, start = performance.now();
  const tick = (t) => {
    const p = Math.min(1, (t - start) / dur);
    node.textContent = Math.round(target * (1 - Math.pow(1 - p, 3))).toLocaleString();
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

/* ---------------- search ---------------- */

const resultBox = $("#result");

async function runQuery(rawInput) {
  // Push the centered search block upward and reveal the result area.
  // While a query is in flight, body.waiting hides the About section so the
  // waiting card stays at the vertical center of the screen.
  document.body.classList.add("queried", "waiting");
  let name;
  try {
    name = normalizeInput(rawInput);
  } catch (e) {
    document.body.classList.remove("waiting");
    resultBox.hidden = false;
    resultBox.replaceChildren(renderError(e.message, "info"));
    return;
  }

  resultBox.hidden = false;
  resultBox.replaceChildren(renderLoading("Looking up suffix in the Whois9 registry…"));
  resultBox.scrollIntoView({ behavior: "smooth", block: "nearest" });

  try {
    await loadRegistry();
  } catch {
    document.body.classList.remove("waiting");
    resultBox.replaceChildren(renderError("Could not load the suffix registry (data/rdap-suffixes.json).", "err"));
    return;
  }

  const result = await queryDomain(name, (msg) => {
    resultBox.replaceChildren(renderLoading(msg));
  });

  history.replaceState(null, "", `?domain=${encodeURIComponent(name)}`);
  document.title = `${name} — Whois9`;
  document.body.classList.remove("waiting");
  resultBox.replaceChildren(result.ok ? renderSuccess(result) : renderFailure(result));
}

function renderLoading(msg) {
  const box = el("div", "result-card");
  const inner = el("div", "loading-box");
  inner.append(el("div", "spinner"), el("span", null, msg));
  box.append(inner);
  return box;
}

function renderError(msg, kind) {
  const notice = el("div", `notice ${kind}`);
  notice.append(el("span", null, msg));
  return notice;
}

/* ---------------- result rendering ---------------- */

/**
 * Standard result presentation: a formatted view plus a View/Raw switch at
 * the top-right of the card. Raw shows the registry's RFC 9083 JSON with a
 * copy button. No transport metadata (endpoint host, mode, latency, suffix
 * source) is displayed.
 */
function renderSuccess(result) {
  const d = result.data;
  const card = el("div", "result-card");

  // head: dot + domain on the left, status chips + View/Raw switch right
  const head = el("div", "result-head");
  const statuses = Array.isArray(d.status) ? d.status : [];
  const worst = statuses.some(s => describeStatus(s).cls === "bad")
    ? "err" : statuses.length ? "ok" : "idle";
  head.append(el("span", `dot ${worst}`));
  head.append(el("span", "domain", d.ldhName || d.unicodeName || result.name));

  const right = el("div", "head-right");
  const chips = el("div", "status-chips");
  for (const s of statuses) {
    const { label, cls } = describeStatus(s);
    chips.append(el("span", `status-chip ${cls === "bad" ? "s-bad" : cls === "ok" ? "s-ok" : ""}`, label));
  }
  if (chips.children.length) right.append(chips);

  const viewBody = el("div", "result-body");
  const rawBody = rawPane(JSON.stringify(d, null, 2));
  right.append(makeSwitch(() => {
    viewBody.hidden = false;
    rawBody.hidden = true;
  }, () => {
    viewBody.hidden = true;
    rawBody.hidden = false;
  }));
  head.append(right);
  card.append(head);

  // formatted view: key facts
  const facts = el("div", "kv-grid");
  if (d.handle) facts.append(kv("Registry handle", d.handle));
  if (d.unicodeName && d.unicodeName !== d.ldhName) facts.append(kv("Unicode name", d.unicodeName));
  if (d.port43) facts.append(kv("Registry WHOIS server", d.port43));
  const dbUpdated = (d.events || []).find(e => e.eventAction === "last update of RDAP database");
  if (dbUpdated) facts.append(kv("RDAP database updated", fmtDate(dbUpdated.eventDate)));

  // DNSSEC (RFC 9083 §4.7 secureDNS): delegation status + record material
  const sd = (d.secureDNS && typeof d.secureDNS === "object") ? d.secureDNS : null;
  const hasDnssecData = sd && ((sd.dsData?.length) || (sd.keyData?.length) || sd.delegationSigned !== undefined);
  if (hasDnssecData) {
    facts.append(kv("DNSSEC",
      sd.delegationSigned === undefined ? "Unknown" :
      sd.delegationSigned ? "Signed" : "Unsigned"));
    if (sd.maxSigLife) facts.append(kv("Max signature lifetime", `${sd.maxSigLife} s`));
  }
  if (facts.children.length) viewBody.append(facts);

  // DNSSEC records (DS / DNSKEY material published for the delegation)
  if (sd && ((sd.dsData?.length) || (sd.keyData?.length))) {
    const block = subblock("DNSSEC records");
    const table = el("table", "events");
    const thead = el("thead");
    const hr = el("tr");
    hr.append(el("th", null, "Type"), el("th", null, "Key tag"),
              el("th", null, "Algorithm"), el("th", null, "Digest type"));
    thead.append(hr); table.append(thead);
    const tbody = el("tbody");
    for (const ds of sd.dsData || []) {
      const tr = el("tr");
      tr.append(el("td", null, "DS"), el("td", null, String(ds.keyTag ?? "—")),
                el("td", null, String(ds.algorithm ?? "—")), el("td", null, String(ds.digestType ?? "—")));
      tbody.append(tr);
    }
    for (const k of sd.keyData || []) {
      const tr = el("tr");
      tr.append(el("td", null, "DNSKEY"), el("td", null, String(k.keyTag ?? "—")),
                el("td", null, String(k.algorithm ?? "—")), el("td", null, "—"));
      tbody.append(tr);
    }
    table.append(tbody);
    block.append(table);
    viewBody.append(block);
  }

  // registrar with its abuse contact (RFC 9083 entities)
  const entities = Array.isArray(d.entities) ? d.entities : [];
  const registrar = entities.find(e => (e.roles || []).includes("registrar"));
  let abuse = findAbuseContact(entities, registrar);
  const regUrl = registrarUrl(registrar);
  const ianaId = registrar?.publicIds?.find(p => /iana registrar id/i.test(p.type || ""))?.identifier;
  const abuseShown = registrar || abuse;
  if (abuseShown) {
    const block = subblock("Registrar");
    if (registrar) {
      const name = vcardName(registrar) || registrar.handle || "";
      const row = el("div", "entity");
      row.append(el("span", "role", "Registrar"));
      row.append(el("span", "who", [name, registrar.handle && registrar.handle !== name ? `(${registrar.handle})` : null].filter(Boolean).join(" ")));
      if (ianaId) row.append(el("span", "extra", `IANA Registrar ID: ${ianaId}`));
      block.append(row);
    }
    if (regUrl) {
      const row = el("div", "entity");
      row.append(el("span", "role", "URL"));
      const a = el("a", "who", regUrl);
      a.href = regUrl;
      a.target = "_blank";
      a.rel = "noopener";
      row.append(a);
      block.append(row);
    }
    if (abuse) {
      const emails = entityEmails(abuse);
      const tel = vcardTel(abuse);
      if (emails.length || tel) {
        const row = el("div", "entity");
        row.append(el("span", "role", "Abuse contact"));
        row.append(el("span", "who", [emails.join(", "), tel].filter(Boolean).join(" · ")));
        block.append(row);
      } else {
        abuse = null; // nothing displayable — leave it to the generic list
      }
    }
    if (block.children.length) {
      block.classList.add("entity-list");
      viewBody.append(block);
    }
  }

  // events
  const events = (d.events || []).filter(e => e.eventAction !== "last update of RDAP database");
  if (events.length) {
    const block = subblock("Events");
    const table = el("table", "events");
    const thead = el("thead");
    const hr = el("tr");
    hr.append(el("th", null, "Event"), el("th", null, "Date (UTC)"));
    thead.append(hr); table.append(thead);
    const tbody = el("tbody");
    for (const ev of events) {
      const tr = el("tr");
      tr.append(el("td", null, EVENT_LABELS[ev.eventAction] || ev.eventAction));
      tr.append(el("td", null, fmtDate(ev.eventDate)));
      tbody.append(tr);
    }
    table.append(tbody);
    block.append(table);
    viewBody.append(block);
  }

  // nameservers
  const ns = (d.nameservers || []).map(n => n.ldhName || n.unicodeName).filter(Boolean);
  if (ns.length) {
    const block = subblock(`Nameservers (${ns.length})`);
    for (const n of ns) {
      const row = el("div", "entity");
      row.append(el("span", "who", n));
      block.append(row);
    }
    block.classList.add("entity-list");
    viewBody.append(block);
  }

  // entities (generic list; registrar/abuse already shown above are skipped)
  const generic = entities.filter(e => e !== registrar && e !== abuse);
  if (generic.length) {
    const block = subblock("Entities");
    for (const ent of generic) {
      const roles = (ent.roles || []).join(", ");
      const name = vcardName(ent) || ent.handle || "";
      const row = el("div", "entity");
      row.append(el("span", "role", ROLE_LABELS[ent.roles?.[0]] || roles || "entity"));
      row.append(el("span", "who", [name, ent.handle && ent.handle !== name ? `(${ent.handle})` : null].filter(Boolean).join(" ")));
      const emails = entityEmails(ent);
      const pubIds = (ent.publicIds || []).map(p => `${p.type}: ${p.identifier}`).join(" · ");
      const extras = [];
      if (emails.length) extras.push(`email: ${emails.join(", ")}`);
      if (pubIds) extras.push(pubIds);
      if (extras.length) row.append(el("span", "extra", extras.join(" · ")));
      block.append(row);
    }
    block.classList.add("entity-list");
    viewBody.append(block);
  }

  card.append(viewBody, rawBody);
  return card;
}

function renderFailure(result) {
  const card = el("div", "result-card");
  const head = el("div", "result-head");
  const isAvailable = result.kind === "notfound";
  const dotCls = { notfound: "ok", nordap: "warn", nosuffix: "warn", rate: "warn", server: "err", network: "err" };
  head.append(el("span", `dot ${dotCls[result.kind] || "idle"}`));
  head.append(el("span", "domain", result.name));
  if (isAvailable) {
    head.append(el("span", "status-chip s-ok", "likely available"));
  } else if (result.status) {
    head.append(el("span", "status-chip s-bad", `HTTP ${result.status}`));
  }

  const viewBody = el("div", "result-body");
  let rawBody = null;

  if (result.data) {
    rawBody = rawPane(JSON.stringify(result.data, null, 2));
    const right = el("div", "head-right");
    right.append(makeSwitch(() => {
      viewBody.hidden = false;
      rawBody.hidden = true;
    }, () => {
      viewBody.hidden = true;
      rawBody.hidden = false;
    }));
    head.append(right);
  }
  card.append(head);

  const notice = el("div", `notice ${isAvailable ? "info" : result.kind === "network" || result.kind === "server" ? "err" : "warn"}`);
  if (isAvailable) {
    notice.append(el("span", null,
      `The registry reports no such object (RFC 9083 §6) — in most cases that means ` +
      `${result.name} is unregistered and available to register. The registrar ` +
      `confirms final availability at checkout.`));
  } else {
    notice.append(el("span", null, result.message));
  }
  viewBody.append(notice);

  // Registration call-to-action on "not found": only community suffixes with
  // a `register_url` link straight to the registry operator's own site.
  // (Registrar partnership CTA — SpaceShip — intentionally not enabled yet.)
  if (isAvailable && result.entry?.register_url) {
    const cta = el("div", null);
    cta.style.display = "flex";
    cta.style.gap = "0.75rem";
    cta.style.flexWrap = "wrap";
    const reg = result.entry.register_url;
    const a = el("a", "btn-primary", `Register at the registry — ${new URL(reg).host}`);
    a.href = reg;
    a.target = "_blank";
    a.rel = "noopener";
    cta.append(a);
    viewBody.append(cta);
  }

  // PR call-to-action for missing suffixes / missing RDAP
  if (result.kind === "nordap" || result.kind === "nosuffix") {
    const cta = el("div", null);
    cta.style.display = "flex";
    cta.style.gap = "0.75rem";
    cta.style.flexWrap = "wrap";
    const a = el("a", "btn-primary", "Submit this registry via pull request");
    a.href = "https://github.com/whois9/whois9";
    a.target = "_blank";
    a.rel = "noopener";
    cta.append(a);
    const reg = result.entry?.register_url;
    if (reg) {
      const b = el("a", "btn-ghost", `Registry website — ${new URL(reg).host}`);
      b.href = reg;
      b.target = "_blank";
      b.rel = "noopener";
      cta.append(b);
    }
    viewBody.append(cta);
  }

  if (rawBody) card.append(viewBody, rawBody);
  else card.append(viewBody);
  return card;
}

/* ---------------- View/Raw switch ---------------- */

/** Segmented View/Raw switch; onView/onRaw fire on activation. */
function makeSwitch(onView, onRaw) {
  const wrap = el("div", "view-switch");
  const viewBtn = el("button", "vs-btn active", "View");
  const rawBtn = el("button", "vs-btn", "Raw");
  viewBtn.type = "button";
  rawBtn.type = "button";
  const activate = (btn) => {
    for (const b of [viewBtn, rawBtn]) b.classList.toggle("active", b === btn);
  };
  viewBtn.addEventListener("click", () => { activate(viewBtn); onView(); });
  rawBtn.addEventListener("click", () => { activate(rawBtn); onRaw(); });
  wrap.append(viewBtn, rawBtn);
  return wrap;
}

/** Raw pane: copy toolbar + highlighted RFC 9083 JSON. */
function rawPane(json) {
  const pane = el("div", "raw-pane");
  const bar = el("div", "raw-toolbar");
  const copy = el("button", "copy-btn", "Copy");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(json);
      copy.textContent = "Copied";
      setTimeout(() => { copy.textContent = "Copy"; }, 1200);
    } catch {
      copy.textContent = "Copy failed";
      setTimeout(() => { copy.textContent = "Copy"; }, 1200);
    }
  });
  bar.append(copy);
  const pre = el("pre", "raw-json");
  pre.innerHTML = highlightJSON(json);
  pane.append(bar, pre);
  pane.hidden = true;
  return pane;
}

function kv(label, value) {
  const box = el("div", "kv");
  box.append(el("div", "k", label));
  box.append(el("div", "v", String(value)));
  return box;
}

/** First telephone number in a vCard array. */
function vcardTel(entity) {
  const v = entity?.vcardArray?.[1];
  if (!Array.isArray(v)) return null;
  const tel = v.find(f => f[0] === "tel" && typeof f[3] === "string" && f[3]);
  return tel ? tel[3] : null;
}

/** Registrar URL: first http(s) link href, else the vCard URL field. */
function registrarUrl(entity) {
  if (!entity) return null;
  const fromLinks = (entity.links || [])
    .map(l => l.href)
    .find(h => typeof h === "string" && /^https?:\/\//i.test(h));
  if (fromLinks) return fromLinks;
  const v = entity?.vcardArray?.[1];
  if (!Array.isArray(v)) return null;
  const url = v.find(f => f[0] === "url" && typeof f[3] === "string" && f[3]);
  return url ? url[3] : null;
}

/** Abuse contact: registrar's nested entity first, then top-level. */
function findAbuseContact(entities, registrar) {
  const pools = [];
  if (registrar?.entities) pools.push(...registrar.entities);
  pools.push(...entities);
  return pools.find(e => (e.roles || []).includes("abuse")) || null;
}

function subblock(title) {
  const block = el("div", "subblock");
  block.append(el("div", "subblock-title", title));
  return block;
}

/* ---------------- JSON highlight (escape-first, safe) ---------------- */

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlightJSON(json) {
  const esc = escapeHtml(json);
  return esc.replace(
    /("(\\u[\da-fA-F]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false)\b|\bnull\b|-?\d+(\.\d+)?([eE][+-]?\d+)?)/g,
    (m) => {
      let cls = "j-num";
      if (/^"/.test(m)) cls = /:$/.test(m) ? "j-key" : "j-str";
      else if (/true|false/.test(m)) cls = "j-bool";
      else if (/null/.test(m)) cls = "j-null";
      return `<span class="${cls}">${m}</span>`;
    }
  );
}

/* ---------------- wiring ---------------- */

$("#search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const v = $("#search-input").value.trim();
  if (v) runQuery(v);
});

for (const chip of document.querySelectorAll(".examples .chip")) {
  chip.addEventListener("click", () => {
    $("#search-input").value = chip.dataset.domain;
    runQuery(chip.dataset.domain);
  });
}

// deep link: ?domain=example.com or #example.com
window.addEventListener("DOMContentLoaded", () => {
  const qs = new URLSearchParams(location.search).get("domain");
  const hash = location.hash.startsWith("#") ? decodeURIComponent(location.hash.slice(1)) : null;
  const initial = qs || (hash && !["how"].includes(hash) ? hash : null);
  if (initial) {
    $("#search-input").value = initial;
    runQuery(initial);
  }
});

fillStats();
