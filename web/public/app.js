// NYC Taxi at Scale: front end.
// Login: Amazon Cognito (auth.js). Locally, scripts/dev.sh runs a Cognito stand-in, so no AWS
// account is needed. Data: the API under /api/* (Lambda behind API Gateway and CloudFront).
import * as auth from "./auth.js";

const $ = (id) => document.getElementById(id);
// Escape anything inserted with innerHTML (defence in depth against XSS).
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const SERVICE_LABEL = { yellow: "Yellow taxi", green: "Green taxi", fhvhv: "Uber / Lyft" };
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
// Every colour must read on both the light and the dark background.
const COLORS = { "Yellow taxi": "#E0A800", "Green taxi": "#2E9E5B", Uber: "#4C6EF5", Lyft: "#D6339B",
  Via: "#15AABF", Juno: "#868E96", "Other HVFHV": "#ADB5BD",
  JFK: "#4C6EF5", LGA: "#E8590C", EWR: "#2E9E5B",
  yellow: "#E0A800", green: "#2E9E5B", fhvhv: "#4C6EF5",
  Manhattan: "#F5B301", Brooklyn: "#4C6EF5", Queens: "#D6339B", Bronx: "#2E9E5B", "Staten Island": "#15AABF" };
const PAGES = {
  overview: ["Overview", "The big picture: how many trips each company carried, how market share shifted, and the headline numbers for the year and services you pick above."],
  demand: ["Demand", "When New Yorkers ride: pickups for every hour of the week, so peaks and quiet times stand out."],
  geography: ["Geography", "Where rides start: the busiest pickup zones, and trips to and from the three airports."],
  money: ["Money", "What rides cost: average fares and price per mile by borough, and how riders tip by payment type."],
  congestion: ["Congestion", "How fast traffic moves: speeds in Manhattan before and after congestion pricing (5 Jan 2025), and by hour of day."],
  quality: ["Data quality", "How trustworthy the data is: which of the 7 validation rules rejected records, and how the reject rate changes month to month. These charts cover all years."],
  performance: ["Cloud performance", "How the pipeline runs on AWS: Spark job time and cost of a full run on the whole dataset, and a log of every run."],
};

// ------------------------------------------------------------------ auth
const cfg = await auth.init();
if (cfg.local) $("env-note").textContent = "Local mode: accounts live in a Cognito stand-in on this computer.";

// Security: never reveal whether an email is registered (prevents account enumeration).
const PW_MIN = 8;
const friendly = (e) => {
  if (e instanceof TypeError) return "Network problem. Check your connection and try again.";
  return ({
    NotAuthorizedException: "Incorrect email or password.",
    UserNotFoundException: "Incorrect email or password.",
    UsernameExistsException: "Could not create that account. Try signing in instead.",
    InvalidPasswordException: `Password must be at least ${PW_MIN} characters.`,
    InvalidParameterException: "Please check the email address and password.",
    CodeMismatchException: "That code isn't right. Check the email and try again.",
    ExpiredCodeException: "That code has expired. Send a new one.",
    LimitExceededException: "Too many attempts. Please wait a moment and try again.",
    TooManyRequestsException: "Too many attempts. Please wait a moment and try again.",
    TooManyFailedAttemptsException: "Too many attempts. Please wait a moment and try again.",
  })[e.code] || "Something went wrong. Please try again.";
};

let mode = "signin";
let pendingPassword = "";   // kept in memory only, to sign in right after the email code is confirmed
function setMode(m) {
  mode = m;
  const confirm = m === "confirm";
  $("mode-signin").classList.toggle("active", m === "signin");
  $("mode-signup").classList.toggle("active", m === "signup");
  $("mode-signin").setAttribute("aria-selected", m === "signin");
  $("mode-signup").setAttribute("aria-selected", m === "signup");
  $("auth-heading").textContent = { signin: "Welcome back", signup: "Create your account", confirm: "Check your email" }[m];
  $("auth-sub").textContent = {
    signin: "Sign in to explore the dashboard.",
    signup: "It takes ten seconds. No credit card, ever.",
    confirm: `We sent a 6-digit code to ${$("email").value.trim()}. Enter it to finish.`,
  }[m];
  document.querySelector("#submit-btn .btn-label").textContent = { signin: "Sign in", signup: "Create account", confirm: "Confirm email" }[m];
  $("password").autocomplete = m === "signin" ? "current-password" : "new-password";
  $("password-field").classList.toggle("hidden", confirm);
  $("code-field").classList.toggle("hidden", !confirm);
  $("resend-btn").classList.toggle("hidden", !confirm);
  $("email").readOnly = confirm;
  $("login-error").textContent = "";
  if (confirm) $("code").focus();
}
$("mode-signin").onclick = () => setMode("signin");
$("mode-signup").onclick = () => setMode("signup");
$("pw-toggle").onclick = () => {
  const show = $("password").type === "password";
  $("password").type = show ? "text" : "password";
  $("pw-toggle").textContent = show ? "Hide" : "Show";
  $("pw-toggle").setAttribute("aria-label", show ? "Hide password" : "Show password");
};
$("resend-btn").onclick = async () => {
  try { await auth.resendCode($("email").value.trim()); $("login-error").textContent = "A new code is on its way."; }
  catch (e) { $("login-error").textContent = friendly(e); }
};

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const email = $("email").value.trim(), pw = $("password").value;
  $("email").removeAttribute("aria-invalid"); $("password").removeAttribute("aria-invalid");
  if (mode !== "confirm") {
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      $("email").setAttribute("aria-invalid", "true");
      $("login-error").textContent = "Please enter a valid email address."; return;
    }
    if (pw.length < PW_MIN) {
      $("password").setAttribute("aria-invalid", "true");
      $("login-error").textContent = `Password must be at least ${PW_MIN} characters.`; return;
    }
  }
  const btn = $("submit-btn");
  btn.disabled = true; btn.classList.add("loading"); $("login-error").textContent = "";
  try {
    if (mode === "signin") {
      await auth.signIn(email, pw);
    } else if (mode === "signup") {
      if (await auth.signUp(email, pw)) await auth.signIn(email, pw);
      else { pendingPassword = pw; setMode("confirm"); }
    } else {
      await auth.confirmSignUp(email, $("code").value.trim());
      await auth.signIn(email, pendingPassword);
      pendingPassword = "";
    }
  } catch (e) {
    if (e.code === "UserNotConfirmedException") { pendingPassword = pw; setMode("confirm"); }
    else $("login-error").textContent = friendly(e);
  } finally {
    btn.disabled = false; btn.classList.remove("loading");
  }
});
$("signout-btn").addEventListener("click", () => auth.signOut());

async function onAuthChange(user, reason = "") {
  $("login-view").classList.toggle("hidden", !!user);
  $("app-view").classList.toggle("hidden", !user);
  if (user) {
    $("user-email").textContent = user.email;
    $("avatar").textContent = (user.email || "?")[0].toUpperCase();
    $("password").value = ""; $("code").value = "";
    await start();
  } else {
    setMode("signin");
    showError("");   // clears a leftover dashboard error before the next sign-in
    if (reason) $("login-error").textContent = reason;
  }
}
auth.onChange(onAuthChange);

// ------------------------------------------------------------------ API
async function api(path) {
  const token = await auth.idToken();
  const r = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
  if (r.status === 401) { auth.signOut(auth.SESSION_EXPIRED); throw new Error(auth.SESSION_EXPIRED); }
  if (!r.ok) throw new Error(`Could not load data (HTTP ${r.status}). Please try again.`);
  return r.json();
}

// ------------------------------------------------------------------ state + controls
const state = { meta: null, year: null, services: [], tab: "overview", started: false };
const qs = (extra = {}) => new URLSearchParams({ services: state.services.join(","), ...extra }).toString();

function showError(msg) {
  if (!auth.currentUser()) msg = "";   // signed out meanwhile: the sign-in page shows the reason
  $("app-error").textContent = msg || "";
  $("app-error").classList.toggle("hidden", !msg);
}

async function start() {
  if (state.started) return render();
  state.started = true;
  try { state.meta = await api("/api/meta"); }
  catch (e) { showError(e.message); state.started = false; return; }
  const m = state.meta;
  state.year = m.years[m.years.length - 1];
  state.services = [...m.services];
  $("year").innerHTML = m.years.map((y) => `<option ${y === state.year ? "selected" : ""}>${esc(y)}</option>`).join("");
  $("year").onchange = () => { state.year = +$("year").value; render(); };
  $("services").innerHTML = m.services.map((s) =>
    `<label class="chip" style="--c:${COLORS[s] || "#888"}"><input type="checkbox" value="${esc(s)}" checked>` +
    `<span class="dot"></span>${esc(SERVICE_LABEL[s] || s)}</label>`).join("");
  $("services").onchange = () => {
    state.services = [...document.querySelectorAll("#services input:checked")].map((i) => i.value);
    render();
  };
  document.querySelectorAll(".tabs button").forEach((b) => b.onclick = () => switchTab(b.dataset.tab));
  switchTab("overview");
}

function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".tabs button").forEach((x) => {
    x.classList.toggle("active", x.dataset.tab === tab);
    x.setAttribute("aria-selected", x.dataset.tab === tab);
  });
  document.querySelectorAll("main .panel").forEach((s) => s.classList.toggle("hidden", s.dataset.panel !== tab));
  $("page-title").textContent = PAGES[tab][0];
  $("page-sub").textContent = PAGES[tab][1];
  render();
}

// Tell the user when a selected service has no data for the selected year (instead of a silent 0).
function coverageNote() {
  const cov = state.meta.coverage || {};
  const missing = state.services.filter((s) => cov[s] && !cov[s].years.includes(state.year));
  // Services that only have part of the selected year (e.g. Uber/Lyft start Feb 2019; the
  // latest year stops at the last published month), grouped by the months they do cover.
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const partial = {};
  if (state.year) {
    state.services.filter((s) => cov[s] && cov[s].years.includes(state.year)).forEach((s) => {
      const from = cov[s].first.startsWith(`${state.year}-`) ? +cov[s].first.slice(5) : 1;
      const to = cov[s].last.startsWith(`${state.year}-`) ? +cov[s].last.slice(5) : 12;
      if (from > 1 || to < 12) (partial[`${MON[from - 1]}–${MON[to - 1]} ${state.year}`] ||= []).push(SERVICE_LABEL[s] || s);
    });
  }
  const parts = [];
  if (missing.length) parts.push("No data for " + missing.map((s) =>
    `${SERVICE_LABEL[s] || s} in ${state.year} (available ${cov[s].first} → ${cov[s].last})`).join("; "));
  Object.entries(partial).forEach(([range, names]) => parts.push(
    `Partial year: ${names.join(", ")} ${names.length > 1 ? "have" : "has"} data for ${range} only`));
  const el = $("coverage-note");
  if (!parts.length) { el.classList.add("hidden"); return; }
  el.textContent = "ℹ️ " + parts.join(". ") + ".";
  el.classList.remove("hidden");
}

async function render() {
  showError("");
  if (!state.services.length) { $("coverage-note").classList.add("hidden"); showError("Select at least one service to see data."); return; }
  coverageNote();
  try {
    await RENDER[state.tab]();
    // Charts drawn while hidden get a default width; fit them to their cards now.
    document.querySelectorAll(`.panel[data-panel="${state.tab}"] .js-plotly-plot`).forEach((p) => Plotly.Plots.resize(p));
  } catch (e) { showError(e.message); }
}

// ------------------------------------------------------------------ charts
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function layout(extra = {}) {
  return { paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)", autosize: true,
    font: { family: "Inter, system-ui, sans-serif", color: css("--text"), size: 12 },
    margin: { t: 16, r: 12, b: 56, l: 60 }, legend: { orientation: "h", y: -0.2 },
    hoverlabel: { font: { family: "Inter, system-ui, sans-serif" } },
    xaxis: { gridcolor: css("--border"), zeroline: false }, yaxis: { gridcolor: css("--border"), zeroline: false }, ...extra };
}
function plot(id, title, traces, lay) {
  const el = $(id);
  el.closest(".card").querySelector(".card-title").textContent = title;
  return Plotly.react(el, traces, lay, { responsive: true, displaylogo: false,
    modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"] });
}
const groupBy = (rows, key) => rows.reduce((a, r) => ((a[r[key]] ||= []).push(r), a), {});
const fmt = (n) => n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : Math.round(n).toLocaleString();
// Shade the selected year on all-years timelines so the year filter is always visible.
const yearBand = (y) => ({ type: "rect", xref: "x", yref: "paper", x0: `${y}-01-01`, x1: `${y}-12-31`, y0: 0, y1: 1,
  fillcolor: "rgba(245,179,1,0.13)", line: { width: 0 }, layer: "below" });
const selectedLabel = () => state.services.length === state.meta.services.length
  ? "all services" : state.services.map((s) => SERVICE_LABEL[s] || s).join(" + ");
const congestionLine = { type: "line", x0: "2025-01", x1: "2025-01", yref: "paper", y0: 0, y1: 1,
  line: { dash: "dash", color: "#E03131", width: 1.5 } };

function countUp(el, target, format) {
  const t0 = performance.now(), dur = 900;
  const step = (t) => {
    const k = Math.min(1, (t - t0) / dur), eased = 1 - Math.pow(1 - k, 3);
    el.textContent = format(target * eased);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

const RENDER = {
  async overview() {
    // KPIs follow BOTH filters (selected year + selected services).
    const s = await api("/api/summary?" + qs({ year: state.year }));
    const y = state.year;
    const kpis = [
      ["🚕", `Trips in ${y}`, s.total_rows, fmt, "#F5B301"],
      ["✅", `Valid trips in ${y}`, s.valid_rows, fmt, "#2E9E5B"],
      ["🧹", "Rejected by quality rules", s.reject_rate * 100, (v) => v.toFixed(2) + "%", "#E03131"],
      ["🎟️", `Average fare in ${y}`, s.avg_fare || 0, (v) => "$" + v.toFixed(2), "#4C6EF5"],
      ["💵", `Passenger revenue in ${y}`, s.total_revenue, (v) => "$" + fmt(v), "#D6339B"],
    ];
    $("kpis").innerHTML = kpis.map(([ico, l], i) =>
      `<div class="kpi" style="--k:${kpis[i][4]}"><div class="ico">${ico}</div><div class="v" data-i="${i}">0</div><div class="l">${esc(l)}</div></div>`).join("");
    document.querySelectorAll("#kpis .v").forEach((el) => { const k = kpis[+el.dataset.i]; countUp(el, k[2], k[3]); });

    const rows = await api("/api/monthly?" + qs());
    const by = groupBy(rows, "company");
    plot("c-monthly", `Trips per month, ${selectedLabel()} · all years (highlighted: ${y})`,
      Object.entries(by).map(([c, r]) => ({ x: r.map((d) => d.date), y: r.map((d) => d.trips),
        name: c, type: "scatter", mode: "lines", line: { color: COLORS[c], width: 2.5 } })),
      layout({ shapes: [yearBand(y), congestionLine] }));
    // Market share only for months where EVERY selected service has data
    // (NYC publishes Uber/Lyft records only from Feb 2019, so Jan 2019 would show taxis at 100 %).
    const totals = groupBy(rows, "date");
    const nServices = new Set(rows.map((d) => d.service)).size;
    const complete = new Set(Object.entries(totals)
      .filter(([, r]) => new Set(r.map((d) => d.service)).size === nServices).map(([date]) => date));
    const first = [...complete].sort()[0];
    plot("c-share", `Market share (% of trips), from ${first}: first month with data for every selected service`,
      Object.entries(groupBy(rows.filter((d) => complete.has(d.date)), "company")).map(([c, r]) => ({
        x: r.map((d) => d.date), y: r.map((d) => d.trips / totals[d.date].reduce((s, x) => s + x.trips, 0) * 100),
        name: c, type: "scatter", mode: "lines", stackgroup: "one", line: { color: COLORS[c], width: 0.5 } })),
      layout({ shapes: [yearBand(y)], yaxis: { ticksuffix: "%", range: [0, 100], gridcolor: css("--border") } }));
  },

  async demand() {
    const rows = await api("/api/heatmap?" + qs({ year: state.year }));
    const z = DOW.map(() => Array(24).fill(0));
    rows.forEach((r) => { z[r.pickup_dow - 1][r.pickup_hour] = r.trips; });
    const total = rows.reduce((a, r) => a + r.trips, 0);
    plot("c-heatmap", `Pickups by hour and weekday, ${state.year} · ${selectedLabel()} · ${fmt(total)} trips`,
      [{ z, x: [...Array(24).keys()].map((h) => `${h}:00`), y: DOW, type: "heatmap", colorscale: "YlOrRd",
        hovertemplate: "%{y} %{x}<br>%{z:,} trips<extra></extra>", xgap: 2, ygap: 2 }],
      layout({ yaxis: { autorange: "reversed" }, margin: { t: 16, r: 12, b: 48, l: 48 } }));
  },

  async geography() {
    const z = await api("/api/zones?" + qs({ year: state.year, limit: 20 }));
    z.reverse();
    plot("c-zones", `Top 20 pickup zones, ${state.year} · ${selectedLabel()}`,
      [{ x: z.map((r) => r.trips), y: z.map((r) => `${r.pu_zone_name} · ${r.pu_borough}`), type: "bar", orientation: "h",
        marker: { color: z.map((r) => COLORS[r.pu_borough] || "#868E96") },
        hovertemplate: "%{y}<br>%{x:,} trips<extra></extra>" }],
      layout({ margin: { t: 16, r: 16, b: 40, l: 250 } }));
    const a = await api("/api/airports?" + qs());
    plot("c-airports", `Airport trips per month (pickup or drop-off) · ${selectedLabel()} · all years (highlighted: ${state.year})`,
      Object.entries(groupBy(a, "airport")).map(([ap, r]) => ({ x: r.map((d) => d.date),
        y: r.map((d) => d.trips), name: ap, type: "scatter", mode: "lines", line: { color: COLORS[ap], width: 2.5 } })),
      layout({ shapes: [yearBand(state.year)] }));
  },

  async money() {
    const { boroughs, tips } = await api("/api/money?" + qs({ year: state.year }));
    const b = boroughs.filter((d) => d.trips >= 1000);   // hide tiny, noisy groups
    const bars = (field) => Object.entries(groupBy(b, "service")).map(([s, r]) => ({
      x: r.map((d) => d.pu_borough), y: r.map((d) => d[field]), name: SERVICE_LABEL[s], type: "bar",
      marker: { color: COLORS[s] } }));
    const money = { barmode: "group", yaxis: { tickprefix: "$", gridcolor: css("--border") } };
    plot("c-fare", `Average fare by pickup borough, ${state.year}`, bars("avg_fare"), layout(money));
    plot("c-fpm", "Fare per mile (total fares ÷ total miles)", bars("avg_fare_per_mile"), layout(money));
    const t = tips.filter((r) => r.trips > 100);
    plot("c-tips", "Average tip (% of fare) by payment type",
      Object.entries(groupBy(t, "service")).map(([s, r]) => ({ x: r.map((d) => d.payment),
        y: r.map((d) => d.avg_tip_pct), name: SERVICE_LABEL[s], type: "bar", marker: { color: COLORS[s] } })),
      layout({ barmode: "group", yaxis: { ticksuffix: "%", gridcolor: css("--border") } }));
  },

  async congestion() {
    const { manhattan, speed_by_hour } = await api("/api/congestion?" + qs({ year: state.year }));
    plot("c-manhattan", `Average speed of trips inside Manhattan (mph) · all years (highlighted: ${state.year})`,
      Object.entries(groupBy(manhattan, "service")).map(([s, r]) => ({ x: r.map((d) => d.date),
        y: r.map((d) => d.avg_speed_mph), name: SERVICE_LABEL[s], type: "scatter", mode: "lines",
        line: { color: COLORS[s], width: 2.5 } })),
      layout({ shapes: [yearBand(state.year), congestionLine] }));
    plot("c-speedhour", `Average speed by hour of day and borough, ${state.year}`,
      Object.entries(groupBy(speed_by_hour, "pu_borough")).map(([b, r]) => ({
        x: r.map((d) => d.pickup_hour), y: r.map((d) => d.avg_speed_mph), name: b, type: "scatter",
        mode: "lines+markers", line: { color: COLORS[b], width: 2 }, marker: { size: 5 } })),
      layout({ xaxis: { title: "Hour of day", dtick: 2, gridcolor: css("--border") }, yaxis: { title: "mph", gridcolor: css("--border") } }));
  },

  async quality() {
    const { by_reason, months } = await api("/api/quality");
    plot("c-reasons", "Rows rejected by each quality rule (all years)",
      Object.entries(groupBy(by_reason, "service")).map(([s, r]) => ({ x: r.map((d) => d.reason.replaceAll("_", " ")),
        y: r.map((d) => d.rows), name: SERVICE_LABEL[s], type: "bar", marker: { color: COLORS[s] } })),
      layout({ barmode: "group" }));
    plot("c-rejectrate", "Share of rows rejected per month",
      Object.entries(groupBy(months, "service")).map(([s, r]) => ({
        x: r.map((d) => `${d.year}-${String(d.month).padStart(2, "0")}`), y: r.map((d) => d.reject_rate * 100),
        name: SERVICE_LABEL[s], type: "scatter", mode: "lines", line: { color: COLORS[s], width: 2 } })),
      layout({ yaxis: { ticksuffix: "%", gridcolor: css("--border") } }));
  },

  async performance() {
    const { benchmarks, mapreduce } = await api("/api/performance");
    // Charts compare only runs over the whole dataset (every year and service): a test run on one
    // year must not be mixed with full runs. Every run, test runs included, is in the table below.
    const years = state.meta.years, services = [...state.meta.services].sort().join(",");
    const isFull = (b) => {
      const [from, to = from] = String(b.years).split("-").map(Number);
      return from <= years[0] && to >= years[years.length - 1] && String(b.services).split(",").sort().join(",") === services;
    };
    const ok = benchmarks.filter((b) => b.all_jobs_done && isFull(b));
    $("perf-table").innerHTML = benchmarks.length || mapreduce.length ? "" : `<div class="empty">No benchmark runs yet.</div>`;
    if (!ok.length) {
      ["c-bench-time", "c-bench-cost"].forEach((id) => {
        $(id).closest(".card").querySelector(".card-title").textContent = id === "c-bench-time" ? "Job time by machine size" : "Cost per run";
        $(id).innerHTML = `<div class="empty">⏳ Appears after a full pipeline run on AWS.</div>`;
      });
    } else {
      const label = (d) => `${d.workers} × ${d.worker_type} (${d.vcpus} vCPU)`;
      const byCfg = Object.values(groupBy(ok, "vcpus")).map((r) => {
        const med = (k) => r.map((d) => d[k]).sort((a, b) => a - b)[Math.floor((r.length - 1) / 2)];
        return { label: label(r[0]), vcpus: r[0].vcpus, clean: med("clean_s"), agg: med("aggregate_s"), cost: med("est_cost_usd") };
      }).sort((a, b) => a.vcpus - b.vcpus);
      plot("c-bench-time", "Job time, full dataset (seconds, median of runs)", [
        { x: byCfg.map((d) => d.label), y: byCfg.map((d) => d.clean), name: "clean", type: "bar", marker: { color: "#4C6EF5" } },
        { x: byCfg.map((d) => d.label), y: byCfg.map((d) => d.agg), name: "aggregate", type: "bar", marker: { color: "#F5B301" } }],
        layout({ barmode: "stack" }));
      plot("c-bench-cost", "Estimated cost per full run (USD)", [{ x: byCfg.map((d) => d.label), y: byCfg.map((d) => d.cost),
        type: "bar", marker: { color: "#2E9E5B" } }], layout({ yaxis: { tickprefix: "$", gridcolor: css("--border") } }));
    }
    if (!benchmarks.length && !mapreduce.length) return;
    const rows = [...benchmarks, ...mapreduce];
    const cols = [...new Set(rows.flatMap(Object.keys))];
    $("perf-table").innerHTML = `<table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>${rows.map((r) =>
      `<tr>${cols.map((c) => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</table>`;
  },
};

// Restore a session from this tab (if any) once everything above is defined.
onAuthChange(auth.currentUser());
