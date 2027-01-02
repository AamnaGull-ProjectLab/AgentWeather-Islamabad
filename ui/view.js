"use strict";
const $ = (id) => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const state = data.state;
const escapeText = (x) =>
  String(x)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const fmt = (x) =>
  x === null ? "—" : typeof x === "number" ? +x.toFixed(4) : escapeText(x);
const names = {
  temperature: "Temperature · °C",
  aqi: "US AQI",
  humidity: "Humidity · %",
  rain: "Rain · mm/h",
  wet: "Rain chance · %",
  uv: "UV index",
  wind: "Wind · km/h",
  bearing: "Wind from · °",
};
const keys = Object.keys(names),
  call = state.calls[0],
  drift = state.checks.filter((c) =>
    ["retrain", "cooldown"].includes(c.action),
  );
const series = (k) =>
  state.ledger
    .filter((r) => r.metric === k)
    .map((r) => r.value * (k === "wet" ? 100 : 1));
const times = state.ledger
  .filter((r) => r.metric === "temperature")
  .map((r) => new Date(r.target.replace(" ", "T")));
const local = (date, opts) =>
  date.toLocaleString("en-GB", { timeZone: "Asia/Karachi", ...opts });
const hour = (i) =>
  local(times[i], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const issued = new Date(data.issued.replace(" ", "T"));
const dateOptions = { day: "numeric", month: "short", year: "numeric" };
const obs = data.observation;
const reading = $("reading");
if (data.replay) {
  reading.style.display = "none";
} else if (Number.isFinite(obs?.celsius) && Number.isFinite(Date.parse(obs.observed_at))) {
  const measured = new Date(obs.observed_at);
  const when = local(measured, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  const stale = Date.now() - measured.getTime() >= 3600000;
  reading.innerHTML = `<div><h2>${stale ? "Older reading" : "Latest reading"}</h2><small>OpenWeather · ${when} PKT</small></div><strong style="font-size:2rem">${obs.celsius.toFixed(1)}°C</strong>`;
} else {
  reading.textContent = "OpenWeather reading unavailable for this update";
}
$("stamp").textContent = "Forecast cycle · " +
  local(issued, { ...dateOptions, hour: "2-digit", minute: "2-digit" }) +
  " PKT" + (data.run_number ? " · Run #" + data.run_number : "");
$("mode").textContent = data.replay
  ? "Historical replay"
  : Date.now() - issued > 7200000
    ? "Update overdue"
    : ["schedule", "watchdog"].includes(data.run_event)
      ? "Automatic update"
      : data.run_event === "workflow_dispatch"
        ? "Manual update"
        : "Forecast snapshot";
$("sources").textContent = data.sources
  ? " · " + Object.values(data.sources).join(" / ")
  : "";
const logs = state.calls.length
  ? state.calls
  : state.bulletin_call
    ? [state.bulletin_call]
    : [];
const reportText = (state.actions.some(x => x.includes("reused"))
  ? "<small>Earlier bulletin · see hourly cards for updated values</small><br>"
  : "") + escapeText(state.report)
  .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
  .replace(/\n+/g, "<br>");
const sourceNotes = (data.diagnostics || []).map(escapeText);
const sourceTable = data.sources
  ? [
      { series: "Weather", source: data.sources.weather_source },
      { series: "Air quality", source: data.sources.air_source },
      { series: "UV and PM2.5", source: "CAMS via Open-Meteo" },
    ]
  : [];
const paths = {
  logo: "M2 16a5 5 0 0 1 5-5 6 6 0 1 1 11 1 4 4 0 1 1 0 8H6a4 4 0 0 1-4-4 M2 4l2 2 M8 1v2 M1 10h2",
  home: "M3 10L12 3 21 10V21H15V14H9V21H3Z",
  pin: "M12 22C8 17 4 13 4 9a8 8 0 1 1 16 0c0 4-4 8-8 13ZM15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  graph: "M9 3h6v6H9zM2 16h6v6H2zM16 16h6v6h-6zM12 9v4M5 16v-3h14v3",
  stats: "M4 20V11M11 20V4M18 20V8",
  model: "M2 12l10-9 10 9-10 8zM2 17l10 6 10-6",
  key: "M11 9a5 5 0 1 1-2-2L15 1h7v6h-4v4h-4l-3 3",
  wave: "M1 13h5l4-10 5 18 3-8h5",
  bell: "M3 18h18l-2-3v-5a7 7 0 0 0-14 0v5ZM10 21h4",
  report: "M5 2h10l4 4v16H5zM9 9h6M9 13h6M9 17h4",
  moon: "M21 15A10 10 0 0 1 9 2a10 10 0 1 0 12 13Z",
  sun: "M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0M12 1v2M12 21v2M1 12h2M21 12h2M4 4l2 2M18 18l2 2M4 20l2-2M18 6l2-2",
  rain: "M6 15a4 4 0 1 1 0-8 6 6 0 0 1 12 1 4 4 0 0 1 0 8H6M9 19l-1 3M15 19l-1 3",
};
const icon = (key, size = 22, color = "currentColor") =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
$("pin").innerHTML = icon("pin", 24);
const table = (rows) => {
  if (!rows.length) return "<p>No entries in this run.</p>";
  const cols = Object.keys(rows[0]);
  return (
    '<div class="scroll"><table><thead><tr>' +
    cols.map((c) => "<th>" + escapeText(c) + "</th>").join("") +
    "</tr></thead><tbody>" +
    rows
      .map(
        (r) =>
          "<tr>" +
          cols.map((c) => "<td>" + fmt(r[c]) + "</td>").join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
};
function chart(values, labels, small = false, focus = -1) {
  const width = small ? 340 : 720,
    height = small ? 84 : 163,
    left = small ? 5 : 54,
    bottom = height - (small ? 8 : 28);
  const lo = Math.min(...values),
    hi = Math.max(...values),
    span = hi - lo || 1;
  const x = (i) =>
    left + (i * (width - left - (small ? 6 : 22))) / (values.length - 1);
  const y = (v) => bottom - ((v - lo) * (bottom - 12)) / span;
  const points = values.map((v, i) => x(i) + "," + y(v)).join(" ");
  let grid = "";
  if (!small) {
    for (let j = 0; j < 3; j++) {
      const v = lo + (span * j) / 2;
      grid += `<path d="M${left} ${y(v)}H${width - 20}" stroke="#ffffff19"/><text x="1" y="${y(v) + 4}">${v.toFixed(2)}</text>`;
    }
    for (let j = 0; j < 6; j++) {
      const i = Math.round((j * (values.length - 1)) / 5);
      grid += `<text text-anchor="middle" x="${x(i)}" y="${height - 5}">${escapeText(labels[i])}</text>`;
    }
  }
  const gradient = small ? "airline" : "trendline";
  return `<svg class="chart" viewBox="0 0 ${width} ${height}" fill="#bac1c9" font-size="13"><defs><linearGradient id="${gradient}"><stop stop-color="#4abaff"/><stop offset=".6" stop-color="#a4adff"/><stop offset="1" stop-color="${small ? "#ffae58" : "#86e0eb"}"/></linearGradient></defs>${grid}<polyline points="${points}" fill="none" stroke="url(#${gradient})" stroke-width="3" stroke-linejoin="round"/>${values.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="${i === focus ? 5 : 4}" fill="${i === focus ? "white" : "transparent"}"><title>${escapeText(labels[i])} · ${v.toFixed(2)}</title></circle>`).join("")}</svg>`;
}
let index = 0,
  page = 0;
const temps = series("temperature"),
  aq = series("aqi");
$("metric").innerHTML = keys
  .map((k) => `<option value="${k}">${names[k]}</option>`)
  .join("");
function trend() {
  const k = $("metric").value;
  $("curve").innerHTML = chart(
    series(k),
    times.map((_, i) => hour(i)),
    false,
    index,
  );
}
function update() {
  const at = (k) => series(k)[index],
    a = aq[index],
    risk = a >= 151;
  $("hero").innerHTML =
    `<div><small>Model forecast · ${local(times[index], { weekday: "long", day: "numeric", month: "short" })} &nbsp; · &nbsp; ${hour(index)} PKT</small><br><strong>${temps[index].toFixed(1)}°</strong></div><div><h2>${Math.round(at("wet"))}% chance of rain</h2><div class="row"><span class="pill">H &nbsp;${Math.max(...temps).toFixed(1)}°</span><span class="pill">L &nbsp;${Math.min(...temps).toFixed(1)}°</span><span class="pill">${at("rain").toFixed(2)} mm</span></div></div>`;
  $("air").innerHTML =
    `<div class="between"><h2>AQI forecast</h2><small>${hour(index)} PKT</small></div><div class="between"><div><strong>${Math.round(a)}</strong> US AQI</div><span class="pill ${risk ? "warn" : ""}">${risk ? "High AQI" : "Below alert level"}</span></div>${chart(
      aq,
      times.map((_, i) => hour(i)),
      true,
      index,
    )}<div class="stats"><div>${Math.round(at("humidity"))}%<small>Humidity</small></div><div>${at("wind").toFixed(1)} km/h<small>Wind · ${Math.round(at("bearing"))}°</small></div><div>${at("uv").toFixed(1)}<small>UV index</small></div></div>`;
  $("range").textContent = page * 8 + 1 + "–" + (page * 8 + 8) + " of 24";
  $("prev").disabled = page === 0;
  $("next").disabled = page === 2;
  $("strip").innerHTML = Array.from({ length: 8 }, (_, j) => {
    const i = page * 8 + j,
      h = Number(hour(i).slice(0, 2)),
      symbol =
        series("wet")[i] >= 50 ? "rain" : h >= 7 && h < 17 ? "sun" : "moon";
    return `<button data-i="${i}" class="${i === index ? "on" : ""}">${hour(i)}${icon(symbol, 24, symbol === "sun" ? "#f5c776" : "#bccfe0")}<b>${Math.round(temps[i])}°</b><small>${Math.round(series("wet")[i])}%</small></button>`;
  }).join("");
  document.querySelectorAll("#strip button").forEach(
    (b) =>
      (b.onclick = () => {
        index = +b.dataset.i;
        update();
      }),
  );
  trend();
}
$("prev").onclick = () => {
  index = 8 * --page;
  update();
};
$("next").onclick = () => {
  index = 8 * ++page;
  update();
};
$("metric").onchange = trend;
const dialog = document.querySelector("dialog");
function show(title, html) {
  $("title").textContent = title;
  $("content").innerHTML = html;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
$("close").onclick = () => dialog.close();
const code = (x) => "<pre>" + escapeText(x) + "</pre>";
const roles = [
  "Forecast Agent",
  "Alert Agent",
  "Weather Report Agent",
  "Drift Agent",
];
const descriptions = [
  state.ledger.length + " predictions · 24 hours",
  state.alerts.length
    ? state.alerts.map((a) => a.title).join(", ")
    : "No rules triggered",
  !call
    ? "Daily bulletin reused"
    : call.status === "ok"
      ? "Groq bulletin"
      : "Fallback bulletin",
  drift.length + " thresholds crossed",
];
function agent(i) {
  const details = [
    "<h3>Forecast ledger · wet is a probability from 0 to 1</h3>" +
      table(
        state.ledger.map((r) => ({
          PKT: hour(r.lead - 1),
          metric: r.metric,
          value: r.value,
          model: r.family,
          lead: r.lead,
        })),
      ),
    "<h3>Six fixed rules</h3>" +
      state.alerts
        .map(
          (a) =>
            `<p>${escapeText(a.title)} · peak ${fmt(a.peak)} · threshold ${a.threshold} · ${a.hours} hours</p>` +
            ["public", "sensitive", "workers"]
              .map((k) => `<p><b>${k}</b> — ${escapeText(a[k])}</p>`)
              .join(""),
        )
        .join("") +
      "<h3>Validation by hour</h3>" +
      table(data.validation.alerts),
    "<p>" +
      reportText +
      "</p><h3>LLM call log</h3>" +
      code(JSON.stringify(logs, null, 2)) +
      "<h3>Failed calls</h3>" +
      table(data.failures),
    "<p>Data drift compares the past seven days with training values. Model drift needs at least 24 matched full-lead forecasts for the same version.</p><p>" +
      (data.training_action && data.training_action !== "none"
        ? escapeText(data.training_action)
        : state.trigger
          ? "Training requested. This record does not confirm a completed fit."
          : "No training requested.") +
      "</p>" +
      table(state.checks) +
      "<h3>Earlier drift log and scheduled events</h3>" +
      table(data.events),
  ];
  show(
    roles[i],
    `<p>${escapeText(state.actions[i])}</p><details><summary>Python implementation · weather/agents.py</summary>${code(data.code.snippets[i])}</details>${details[i]}`,
  );
}
$("agents").innerHTML = roles
  .map(
    (r, i) =>
      `<button><i>${icon(["wave", "bell", "report", "stats"][i], 22, ["#8edcfc", "#ffd18e", "#bbbdff", "#94daba"][i])}</i><span><b>${r}</b><small>${escapeText(descriptions[i])}</small></span><span>›</span></button>`,
  )
  .join("");
document
  .querySelectorAll("#agents button")
  .forEach((b, i) => (b.onclick = () => agent(i)));
function graph() {
  show(
    "LangGraph · execution order",
    "<p>Each node receives the shared run state. Select a node to inspect its output.</p>" +
      roles
        .map((r, i) => `<button class="node">${i + 1}. ${r}</button>`)
        .join("") +
      "<h3>Graph wiring · weather/agents.py</h3>" +
      code(data.code.wiring) +
      "<details><summary>Full Python source</summary>" +
      code(data.code.source) +
      "</details>",
  );
  document
    .querySelectorAll(".node")
    .forEach((b, i) => (b.onclick = () => agent(i)));
}
$("graph").onclick = graph;
$("news").innerHTML =
  "<div class='between'><h2>Weather bulletin</h2><small>" +
  (call?.status === "ok" ? "Groq" : call ? "Rule-based" : "Saved") +
  "</small></div><p>" +
  reportText +
  "</p>";
function explore() {
  show(
    "Historical patterns",
    '<p>Mean by hour in Pakistan · wet is the fraction of rainy hours.</p><select id="field">' +
      $("metric").innerHTML +
      '</select><div id="eda"></div><h3>Summary</h3>' +
      table(keys.map((k) => ({ metric: k, ...data.eda.summary[k] }))) +
      "<h3>Monthly averages</h3>" +
      table(
        Object.entries(data.eda.monthly).map(([month, v]) => ({ month, ...v })),
      ) +
      "<h3>Correlations</h3>" +
      table(keys.map((k) => ({ metric: k, ...data.eda.correlation[k] }))),
  );
  $("field").onchange = () => {
    const k = $("field").value;
    $("eda").innerHTML = chart(
      data.eda.hourly[k].map((v) => (k === "wet" ? 100 * v : v)),
      Array.from({ length: 24 }, (_, i) => i + ":00"),
    );
  };
  $("field").onchange();
}
function models() {
  show(
    "Model performance",
    "<p>Validation · " +
      data.validation.n_validation +
      " hours. Lower RMSE and MAE are better. Wet is scored on a 0–1 scale. Scores describe the models used for this forecast. Any promotions made afterwards apply to subsequent forecasts.</p><h3>First hour · grouped SHAP contributions</h3>" +
      table(keys.map((k) => ({ output: k, ...data.shap[k] }))) +
      "<h3>Validation results</h3>" +
      table(data.validation.scores) +
      (data.validation.excluded?.length
        ? "<h3>Excluded fits</h3>" + table(data.validation.excluded) : "") +
      (data.test ? "<h3>Held-out day</h3>" + table(data.test) : ""),
  );
}
function settings() {
  show(
    "Sources & API setup",
    table(sourceTable) +
      (sourceNotes.length
        ? "<h3>Backup sources in use</h3><p>" +
          sourceNotes.join("<br>") +
          "</p>"
        : "") +
      (data.collected_at
        ? "<p>Last collection · " +
          escapeText(
            local(new Date(data.collected_at), {
              ...dateOptions,
              hour: "2-digit",
              minute: "2-digit",
            }),
          ) +
          " PKT</p>"
        : "") +
      "<p>" +
      (data.replay
        ? "This replay uses the archived Islamabad sample. No live service was called by this dashboard."
        : "This view reads the published snapshot. Credentials stay on the runner.") +
      "</p><p>GitHub → Settings → Secrets and variables → Actions → New repository secret</p>" +
      table([
        {
          service: "OpenWeather",
          secret: "OPENWEATHER_KEY",
          file: "weather/data.py",
        },
        { service: "AQICN", secret: "AQICN_TOKEN", file: "weather/data.py" },
        {
          service: "Hopsworks",
          secret: "HOPSWORKS_API_KEY",
          file: "weather/store.py",
        },
        {
          service: "Hopsworks project name",
          secret: "HOPSWORKS_PROJECT",
          file: "weather/store.py",
        },
        { service: "Groq", secret: "GROQ_API_KEY", file: "weather/agents.py" },
      ]) +
      "<p>Backup estimates keep forecasts available when a station is delayed. A previous-hour input is used only for predictors and is never relabelled as the current observation.</p>",
  );
}
if (data.sources) {
  const weather = data.sources.weather_source.startsWith("OpenWeather")
    ? "OpenWeather"
    : "Open-Meteo";
  const air = data.sources.air_source.startsWith("AQICN") ? "AQICN" : "CAMS";
  $("status").innerHTML =
    '<div class="between"><small>' +
    weather +
    " · " +
    air +
    (data.run_number ? " · Run #" + escapeText(data.run_number) : "") +
    '</small><button id="details">Source details ›</button></div>';
  if (air === "CAMS" && !data.replay) {
    const notice = document.createElement("small");
    notice.textContent = "AQI input · CAMS estimate via Open-Meteo. See source details for station status.";
    $("status").appendChild(notice);
  }
  $("details").onclick = settings;
}
const nav = [
  ["logo", "AgentWeather", () => window.scrollTo(0, 0)],
  [
    "home",
    "Overview",
    () => {
      page = index = 0;
      update();
    },
  ],
  ["graph", "Agents", graph],
  ["stats", "Explore data", explore],
  ["model", "Models and SHAP", models],
  ["key", "API setup", settings],
];
$("rail").innerHTML = nav
  .map(
    ([k, title]) =>
      `<button title="${title}" aria-label="${title}" class="${k === "home" ? "on" : ""}">${icon(k, 24)}</button>`,
  )
  .join("");
document
  .querySelectorAll("nav button")
  .forEach((b, i) => (b.onclick = nav[i][2]));
$("csv").onclick = () => {
  const lines = [
    ["target_utc", ...keys.map((k) => names[k])],
    ...times.map((t, i) => [
      t.toISOString(),
      ...keys.map((k) => series(k)[i].toFixed(4)),
    ]),
  ];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([lines.map((r) => r.join(",")).join("\n")], { type: "text/csv" }),
  );
  a.download = "islamabad-24h.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
update();
