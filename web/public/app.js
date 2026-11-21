// NYC Taxi at Scale: front end.
// Local (localhost): Firebase Auth EMULATOR, no Google account needed.
// Production (Firebase Hosting): config comes from the reserved /__/firebase/init.json URL.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js";
import {
  getAuth, connectAuthEmulator, onAuthStateChanged, signInWithEmailAndPassword,
  createUserWithEmailAndPassword, signOut,
} from "https://www.gstatic.com/firebasejs/10.14.1/firebase-auth.js";

const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const $ = (id) => document.getElementById(id);
const SERVICE_LABEL = { yellow: "Yellow taxi", green: "Green taxi", fhvhv: "Uber / Lyft" };
const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
// Every colour must read on both the light and the dark background.
const COLORS = { "Yellow taxi": "#E0A800", "Green taxi": "#2E9E5B", Uber: "#4C6EF5", Lyft: "#D6339B",
  Via: "#15AABF", Juno: "#868E96", "Other HVFHV": "#ADB5BD",
  JFK: "#4C6EF5", LGA: "#E8590C", EWR: "#2E9E5B",
  yellow: "#E0A800", green: "#2E9E5B", fhvhv: "#4C6EF5" };

// ------------------------------------------------------------------ auth
async function firebaseConfig() {
  if (LOCAL) return { apiKey: "demo-key", authDomain: "demo-nyc-taxi.firebaseapp.com", projectId: "demo-nyc-taxi" };
  const r = await fetch("/__/firebase/init.json");
  return r.json();
}
const app = initializeApp(await firebaseConfig());
const auth = getAuth(app);
if (LOCAL) {
  connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true });
  $("env-note").textContent = "Local mode: accounts live in the Firebase Auth emulator.";
}

const friendly = (e) => ({
  "auth/invalid-credential": "Wrong email or password.",
  "auth/user-not-found": "No account with that email. Use Create account.",
  "auth/wrong-password": "Wrong email or password.",
  "auth/email-already-in-use": "That email already has an account. Sign in instead.",
  "auth/weak-password": "Password must be at least 6 characters.",
  "auth/invalid-email": "That email address is not valid.",
}[e.code] || e.message);

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  $("login-error").textContent = "";
  try { await signInWithEmailAndPassword(auth, $("email").value, $("password").value); }
  catch (e) { $("login-error").textContent = friendly(e); }
});
$("signup-btn").addEventListener("click", async () => {
  $("login-error").textContent = "";
  if (!$("login-form").reportValidity()) return;
  try { await createUserWithEmailAndPassword(auth, $("email").value, $("password").value); }
  catch (e) { $("login-error").textContent = friendly(e); }
});
$("signout-btn").addEventListener("click", () => signOut(auth));

onAuthStateChanged(auth, async (user) => {
  $("login-view").classList.toggle("hidden", !!user);
  $("app-view").classList.toggle("hidden", !user);
  if (user) { $("user-email").textContent = user.email; await start(); }
});

// ------------------------------------------------------------------ API
async function api(path) {
  const token = await auth.currentUser.getIdToken();
  const r = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
  if (r.status === 401) { await signOut(auth); throw new Error("Session expired, please sign in again."); }
  if (!r.ok) throw new Error(`${path} → HTTP ${r.status}`);
  return r.json();
}

// ------------------------------------------------------------------ state + controls
const state = { meta: null, year: null, services: [], tab: "overview", started: false };
const qs = (extra = {}) => new URLSearchParams({ services: state.services.join(","), ...extra }).toString();

async function start() {
  if (state.started) return render();
  state.started = true;
  try { state.meta = await api("/api/meta"); }
  catch (e) { $("app-error").textContent = e.message; return; }
  const m = state.meta;
  state.year = m.years[m.years.length - 1];
  state.services = [...m.services];
  $("year").innerHTML = m.years.map((y) => `<option ${y === state.year ? "selected" : ""}>${y}</option>`).join("");
  $("year").onchange = () => { state.year = +$("year").value; render(); };
  $("services").innerHTML += m.services.map((s) =>
    `<label><input type="checkbox" value="${s}" checked> ${SERVICE_LABEL[s] || s}</label>`).join("");
  $("services").onchange = () => {
    state.services = [...document.querySelectorAll("#services input:checked")].map((i) => i.value);
    render();
  };
  document.querySelectorAll(".tabs button").forEach((b) => b.onclick = () => {
    document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
    state.tab = b.dataset.tab;
    document.querySelectorAll("main section").forEach((s) => s.classList.toggle("hidden", s.dataset.panel !== state.tab));
    render();
  });
  render();
}

async function render() {
  $("app-error").textContent = "";
  if (!state.services.length) { $("app-error").textContent = "Select at least one service."; return; }
  try { await RENDER[state.tab](); } catch (e) { $("app-error").textContent = e.message; }
}

// ------------------------------------------------------------------ charts
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
function layout(title, extra = {}) {
  return { title: { text: title, font: { size: 15 } }, paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { color: css("--text") }, margin: { t: 48, r: 16, b: 48, l: 64 }, legend: { orientation: "h", y: -0.18 },
    xaxis: { gridcolor: css("--border") }, yaxis: { gridcolor: css("--border") }, ...extra };
}
const plot = (id, traces, lay) => Plotly.react(id, traces, lay, { responsive: true, displaylogo: false });
const groupBy = (rows, key) => rows.reduce((a, r) => ((a[r[key]] ||= []).push(r), a), {});
const fmt = (n) => n >= 1e9 ? (n / 1e9).toFixed(2) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n.toLocaleString();
const congestionLine = { type: "line", x0: "2025-01", x1: "2025-01", yref: "paper", y0: 0, y1: 1,
  line: { dash: "dash", color: "#c62828" } };

const RENDER = {
  async overview() {
    const m = state.meta;
    $("kpis").innerHTML = [
      ["Rows processed", fmt(m.total_rows)], ["Valid trips", fmt(m.valid_rows)],
      ["Rejected by quality rules", ((1 - m.valid_rows / m.total_rows) * 100).toFixed(2) + "%"],
      ["Months covered", `${m.months} (${m.first_month} → ${m.last_month})`],
      ["Passenger revenue", "$" + fmt(Math.round(m.total_revenue))],
    ].map(([l, v]) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");
    const rows = await api("/api/monthly?" + qs());
    const by = groupBy(rows, "company");
    plot("c-monthly", Object.entries(by).map(([c, r]) => ({ x: r.map((d) => d.date), y: r.map((d) => d.trips),
      name: c, type: "scatter", mode: "lines", line: { color: COLORS[c] } })),
      layout("Trips per month: the COVID collapse and the rise of Uber/Lyft", { shapes: [congestionLine] }));
    // Market share is only meaningful for months where EVERY selected service has data
    // (e.g. Uber/Lyft data starts in 2024; earlier months would wrongly show taxis at 100 %).
    const totals = groupBy(rows, "date");
    const nServices = new Set(rows.map((d) => d.service)).size;
    const complete = new Set(Object.entries(totals)
      .filter(([, r]) => new Set(r.map((d) => d.service)).size === nServices).map(([date]) => date));
    const shareRows = rows.filter((d) => complete.has(d.date));
    const first = [...complete].sort()[0];
    plot("c-share", Object.entries(groupBy(shareRows, "company")).map(([c, r]) => ({ x: r.map((d) => d.date),
      y: r.map((d) => d.trips / totals[d.date].reduce((s, x) => s + x.trips, 0) * 100),
      name: c, type: "scatter", mode: "lines", stackgroup: "one", line: { color: COLORS[c] } })),
      layout(`Market share (% of trips), from ${first}: first month with data for all selected services`,
        { yaxis: { ticksuffix: "%", range: [0, 100], gridcolor: css("--border") } }));
  },

  async demand() {
    const rows = await api("/api/heatmap?" + qs({ year: state.year }));
    const z = DOW.map(() => Array(24).fill(0));
    rows.forEach((r) => { z[r.pickup_dow - 1][r.pickup_hour] = r.trips; });
    plot("c-heatmap", [{ z, x: [...Array(24).keys()].map((h) => `${h}:00`), y: DOW, type: "heatmap",
      colorscale: "YlOrRd", hovertemplate: "%{y} %{x}<br>%{z:,} trips<extra></extra>" }],
      layout(`When do people ride? Pickups by hour and weekday, ${state.year}`, { yaxis: { autorange: "reversed" } }));
  },

  async geography() {
    const z = await api("/api/zones?" + qs({ year: state.year, limit: 20 }));
    z.reverse();
    plot("c-zones", [{ x: z.map((r) => r.trips), y: z.map((r) => `${r.pu_zone_name} (${r.pu_borough})`),
      type: "bar", orientation: "h", marker: { color: "#E0A800" } }],
      layout(`Top 20 pickup zones, ${state.year}`, { margin: { t: 48, r: 16, b: 40, l: 260 } }));
    const a = await api("/api/airports?" + qs());
    plot("c-airports", Object.entries(groupBy(a, "airport")).map(([ap, r]) => ({ x: r.map((d) => d.date),
      y: r.map((d) => d.trips), name: ap, type: "scatter", mode: "lines", line: { color: COLORS[ap] } })),
      layout("Airport trips per month (pickup or drop-off)"));
  },

  async money() {
    const { boroughs, tips } = await api("/api/money?" + qs({ year: state.year }));
    const bars = (field) => Object.entries(groupBy(boroughs, "service")).map(([s, r]) => ({
      x: r.map((d) => d.pu_borough), y: r.map((d) => d[field]), name: SERVICE_LABEL[s], type: "bar",
      marker: { color: COLORS[s] } }));
    plot("c-fare", bars("avg_fare"), layout(`Average fare by pickup borough, ${state.year}`,
      { barmode: "group", yaxis: { tickprefix: "$", gridcolor: css("--border") } }));
    plot("c-fpm", bars("avg_fare_per_mile"), layout("Average fare per mile",
      { barmode: "group", yaxis: { tickprefix: "$", gridcolor: css("--border") } }));
    const t = tips.filter((r) => r.trips > 100);
    plot("c-tips", Object.entries(groupBy(t, "service")).map(([s, r]) => ({ x: r.map((d) => d.payment),
      y: r.map((d) => d.avg_tip_pct), name: SERVICE_LABEL[s], type: "bar", marker: { color: COLORS[s] } })),
      layout("Average tip (% of fare) by payment type", { barmode: "group", yaxis: { ticksuffix: "%", gridcolor: css("--border") } }));
  },

  async congestion() {
    const { manhattan, speed_by_hour } = await api("/api/congestion?" + qs({ year: state.year }));
    plot("c-manhattan", Object.entries(groupBy(manhattan, "service")).map(([s, r]) => ({ x: r.map((d) => d.date),
      y: r.map((d) => d.avg_speed_mph), name: SERVICE_LABEL[s], type: "scatter", mode: "lines",
      line: { color: COLORS[s] } })),
      layout("Average speed of trips inside Manhattan (mph)", { shapes: [congestionLine] }));
    plot("c-speedhour", Object.entries(groupBy(speed_by_hour, "pu_borough")).map(([b, r]) => ({
      x: r.map((d) => d.pickup_hour), y: r.map((d) => d.avg_speed_mph), name: b, type: "scatter", mode: "lines+markers" })),
      layout(`Average speed by hour of day and borough, ${state.year}`, { xaxis: { title: "Hour", dtick: 2, gridcolor: css("--border") } }));
  },

  async quality() {
    const { by_reason, months } = await api("/api/quality");
    plot("c-reasons", Object.entries(groupBy(by_reason, "service")).map(([s, r]) => ({ x: r.map((d) => d.reason),
      y: r.map((d) => d.rows), name: SERVICE_LABEL[s], type: "bar", marker: { color: COLORS[s] } })),
      layout("Rows rejected by each quality rule", { barmode: "group" }));
    plot("c-rejectrate", Object.entries(groupBy(months, "service")).map(([s, r]) => ({
      x: r.map((d) => `${d.year}-${String(d.month).padStart(2, "0")}`), y: r.map((d) => d.reject_rate * 100),
      name: SERVICE_LABEL[s], type: "scatter", mode: "lines", line: { color: COLORS[s] } })),
      layout("Share of rows rejected per month", { yaxis: { ticksuffix: "%", gridcolor: css("--border") } }));
  },

  async performance() {
    const { benchmarks, mapreduce } = await api("/api/performance");
    if (!benchmarks.length) {
      $("perf-table").innerHTML = `<p class="muted">Benchmarks appear here after the Dataproc scaling experiment runs.</p>`;
      return;
    }
    const ok = benchmarks.filter((b) => b.all_jobs_done);
    const byCfg = Object.values(groupBy(ok, "vcpus")).map((r) => {
      const med = (k) => r.map((d) => d[k]).sort((a, b) => a - b)[Math.floor((r.length - 1) / 2)];
      return { vcpus: r[0].vcpus, clean: med("clean_s"), agg: med("aggregate_s"), cost: med("est_cost_usd") };
    }).sort((a, b) => a.vcpus - b.vcpus);
    plot("c-bench-time", [
      { x: byCfg.map((d) => d.vcpus + " vCPU"), y: byCfg.map((d) => d.clean), name: "clean", type: "bar" },
      { x: byCfg.map((d) => d.vcpus + " vCPU"), y: byCfg.map((d) => d.agg), name: "aggregate", type: "bar" }],
      layout("Job time (seconds, median) vs cluster size", { barmode: "stack" }));
    plot("c-bench-cost", [{ x: byCfg.map((d) => d.vcpus + " vCPU"), y: byCfg.map((d) => d.cost), type: "bar",
      marker: { color: "#2E9E5B" } }], layout("Estimated cost per run (USD)", { yaxis: { tickprefix: "$", gridcolor: css("--border") } }));
    const rows = [...benchmarks, ...mapreduce];
    const cols = [...new Set(rows.flatMap(Object.keys))];
    $("perf-table").innerHTML = `<table><tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr>${rows.map((r) =>
      `<tr>${cols.map((c) => `<td>${r[c] ?? ""}</td>`).join("")}</tr>`).join("")}</table>`;
  },
};
