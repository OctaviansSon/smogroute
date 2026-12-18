// SmogRoute front end: plain JavaScript, no build step. Text goes through textContent, never innerHTML.
(() => {
  const $ = (id) => document.getElementById(id);
  const state = { lang: "ru", theme: "dark", last: { trail: null, air: null }, sourceMap: {} };
  const INGEST_COMMAND = "python scripts/load_presets.py && python scripts/ingest_all.py --days 7";
  const t = (key) => (I18N[state.lang][key] ?? I18N.ru[key] ?? key);

  // ---- theme and language, remembered in localStorage ----
  const applyTheme = () => document.documentElement.setAttribute("data-theme", state.theme);
  const applyLang = () => {
    document.documentElement.lang = state.lang;
    document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });
    // re-render the last results in the new language
    if (state.last.trail) renderTrail(state.last.trail);
    if (state.last.air) renderAir(state.last.air);
    if (!state.last.air) setStatus($("air-status"), "");
  };
  const savePrefs = () => localStorage.setItem("smogroute.prefs", JSON.stringify({ lang: state.lang, theme: state.theme }));
  const loadPrefs = () => {
    try { Object.assign(state, JSON.parse(localStorage.getItem("smogroute.prefs") || "{}")); } catch (_) {}
    if (!I18N[state.lang]) state.lang = "ru";
    if (!["auto", "light", "dark"].includes(state.theme)) state.theme = "dark";
  };
  $("theme").addEventListener("change", (e) => { state.theme = e.target.value; applyTheme(); savePrefs(); });
  $("lang").addEventListener("change", (e) => { state.lang = e.target.value; applyLang(); savePrefs(); });

  // ---- tabs ----
  document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === btn.dataset.tab));
  }));

  // ---- toasts (short messages, auto-hide) ----
  const toast = (text, kind = "info") => {
    const host = $("toasts");
    const n = el("div", text, `toast ${kind}`);
    host.append(n);
    setTimeout(() => n.classList.add("out"), 2600);
    setTimeout(() => n.remove(), 3000);
  };
  // ---- empty state with the command that fixes it ----
  const emptyState = (container, command) => {
    const box = el("div", null, "empty");
    box.append(el("div", t("empty_title"), "empty-title"), el("div", t("empty_hint"), "muted"));
    if (command) {
      const code = el("code", command, "cmd");
      const copy = el("button", t("empty_copy"), "copy-btn");
      copy.type = "button";
      copy.addEventListener("click", () => navigator.clipboard?.writeText(command).then(() => toast(t("copied"), "ok")));
      box.append(code, copy);
    }
    container.replaceChildren(box);
  };
  const skeleton = (container, rows = 4) => {
    container.replaceChildren(...Array.from({ length: rows }, () => el("div", null, "skel")));
  };

  // ---- helpers ----
  const setStatus = (node, text, isError = false) => { node.textContent = text || ""; node.classList.toggle("error", isError); };
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text !== undefined && text !== null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const api = async (path) => {
    let r;
    try { r = await fetch(path, { headers: { Accept: "application/json" } }); }
    catch (_) { throw new Error(t("net_error")); }
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(friendly(typeof body.detail === "string" ? body.detail : `${t("err_fetch")} (HTTP ${r.status})`));
    return body;
  };
  const fmt = (v, d = 1) => (v === null || v === undefined ? "—" : Number(v).toFixed(d));
  // Backend times are naive UTC. Show them in Almaty time (Asia/Almaty, UTC+5, no DST since 2024).
  const localTime = (iso) => {
    const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
    if (isNaN(d)) return iso;
    const parts = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Almaty", year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(d);
    const v = Object.fromEntries(parts.map((p) => [p.type, p.value]));
    return `${v.year}-${v.month}-${v.day} ${v.hour}:${v.minute}`;
  };
  // Turn API errors into plain sentences the user can act on.
  const friendly = (msg) => {
    const short = msg.match(/need (\d+) aligned hours for \+(\d+) h, have (\d+)/);
    if (short) return t("err_few_data_n").replace("{need}", short[1]).replace("{have}", short[3]);
    if (/need at least two readings/.test(msg)) return t("err_few_data");
    if (/latest weather observation is missing|No weather observations/.test(msg)) return t("err_no_weather");
    if (/end must be after|longer than 7 days/.test(msg)) return t("err_bad_window");
    if (/^(Internal|ValueError|TypeError|KeyError|LinAlgError|RuntimeError)/.test(msg)) return `${t("err_server")} (${msg.slice(0, 120)})`;
    return msg;
  };
  const defaultWindow = () => {
    const now = new Date();
    const start = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
    start.setMinutes(0, 0, 0);
    const iso = (d) => d.toISOString().slice(0, 16);
    return { start: iso(start), end: iso(new Date(start.getTime() + 12 * 3600 * 1000)) };
  };
  const attributionBlock = (attribution, extra) => {
    const box = el("div");
    if (!attribution || !attribution.length) return box;
    box.append(el("strong", `${t("data_from")}: `));
    attribution.forEach((a, i) => {
      const link = el("a", a.title || a.name);
      link.href = a.homepage; link.target = "_blank"; link.rel = "noopener noreferrer";
      box.append(link);
      if (i < attribution.length - 1) box.append(", ");
    });
    if (extra) box.append(el("div", extra, "muted"));
    box.append(el("div", t("licence_hint"), "muted"));
    return box;
  };

  // ---- trails ----
  const loadPlaces = async () => {
    try {
      const places = await api("/places");
      $("trail-place").replaceChildren(...places.map((p) => {
        const o = el("option", `${p.name} (${p.elevation_m} m)`); o.value = p.id; return o;
      }));
      if (!places.length) setStatus($("trail-status"), t("no_places"));
    } catch (e) { setStatus($("trail-status"), `${t("err_places")}: ${e.message}`, true); }
  };

  const svgEl = (tag, attrs = {}) => {
    const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    return n;
  };
  const renderChart = (hours) => {
    const host = $("trail-chart"); host.replaceChildren();
    if (!hours.length) return;
    const W = 760, H = 220, padL = 44, padR = 44, padT = 18, padB = 30;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("chart_title") });
    const temps = hours.map((h) => h.temperature_c).filter((v) => v != null);
    const tMin = Math.min(...temps, 0) - 2, tMax = Math.max(...temps, 0) + 2;
    const x = (i) => padL + (hours.length === 1 ? 0 : i * (W - padL - padR) / (hours.length - 1));
    const yT = (v) => padT + (1 - (v - tMin) / (tMax - tMin || 1)) * (H - padT - padB);
    const yS = (v) => padT + (1 - v / 100) * (H - padT - padB);
    // zero line for temperature
    svg.append(svgEl("line", { x1: padL, x2: W - padR, y1: yT(0), y2: yT(0), class: "chart-zero" }));
    // score bars (behind)
    hours.forEach((h, i) => {
      const bw = Math.max(6, (W - padL - padR) / hours.length * 0.55);
      svg.append(svgEl("rect", { x: x(i) - bw / 2, y: yS(h.score), width: bw, height: (H - padB) - yS(h.score),
        class: `chart-bar ${h.verdict}` }));
    });
    // temperature line
    const pts = hours.map((h, i) => h.temperature_c == null ? null : `${x(i)},${yT(h.temperature_c)}`).filter(Boolean).join(" ");
    if (pts) svg.append(svgEl("polyline", { points: pts, class: "chart-line" }));
    hours.forEach((h, i) => {
      if (h.temperature_c != null) svg.append(svgEl("circle", { cx: x(i), cy: yT(h.temperature_c), r: 3, class: "chart-dot" }));
      if (i % Math.ceil(hours.length / 8) === 0) {
        const lbl = svgEl("text", { x: x(i), y: H - 8, "text-anchor": "middle", class: "chart-tick" });
        lbl.textContent = localTime(h.observed_at).slice(11);
        svg.append(lbl);
      }
    });
    [tMin + 2, (tMin + tMax) / 2, tMax - 2].forEach((v) => {
      const lbl = svgEl("text", { x: padL - 8, y: yT(v) + 4, "text-anchor": "end", class: "chart-tick" });
      lbl.textContent = `${Math.round(v)}°`; svg.append(lbl);
    });
    [0, 50, 100].forEach((v) => {
      const lbl = svgEl("text", { x: W - padR + 8, y: yS(v) + 4, class: "chart-tick" });
      lbl.textContent = String(v); svg.append(lbl);
    });
    const legend = el("div", `${t("chart_legend")}`, "chart-legend");
    host.append(svg, legend);
  };

  const renderHourCards = (hours) => {
    const host = $("trail-cards"); host.replaceChildren();
    if (!hours.length) return;
    hours.forEach((h) => {
      const c = el("div", null, `hour-card ${h.verdict}`);
      c.append(el("div", localTime(h.observed_at).slice(11), "hc-time"));
      c.append(el("div", `${fmt(h.temperature_c)}°C`, "hc-temp"));
      c.append(el("div", `${fmt(h.wind_ms)} m/s · ${t("col_gust")} ${fmt(h.gust_ms)}`, "hc-sub"));
      c.append(el("div", `${h.score} · ${t(`verdict_${h.verdict}`)}`, "hc-score"));
      if (h.reasons && h.reasons.length) c.append(el("div", h.reasons.map((r) => (I18N[state.lang].reason[r] || r)).join(", "), "hc-sub"));
      host.append(c);
    });
  };

  const renderAgreement = (checks, sourceNames) => {
    const host = $("trail-agreement"); host.replaceChildren();
    const entries = Object.entries(checks || {});
    if (!entries.length) { host.append(el("div", t("no_sources_period"), "muted")); return; }
    const table = el("table", null, "agree-table");
    const head = el("tr"); head.append(el("th", t("variable")));
    sourceNames.forEach((n) => head.append(el("th", n)));
    const thead = el("thead"); thead.append(head); table.append(thead);
    const tbody = el("tbody");
    for (const [variable, info] of entries) {
      const tr = el("tr"); tr.append(el("td", variable));
      sourceNames.forEach((n) => {
        const cell = el("td");
        const s = info.per_source[n];
        if (!s) { cell.textContent = "—"; cell.className = "muted"; }
        else {
          const max = 5;  // scale for the bar: 5 units of the variable
          const w = Math.min(100, (s.mean_abs_diff_vs_reference / max) * 100);
          const bar = el("div", null, "bar"); const fill = el("div", null, "bar-fill");
          fill.style.width = `${w}%`;
          if (s.outlier_hours > 0) fill.classList.add("warn");
          bar.append(fill);
          cell.append(el("span", fmt(s.mean_abs_diff_vs_reference, 2)), bar);
          if (s.outlier_hours > 0) cell.append(el("span", ` ${t("outliers")}: ${s.outlier_hours}`, "warnTxt"));
        }
        tr.append(cell);
      });
      tbody.append(tr);
    }
    table.append(tbody);
    host.append(table);
  };

  const renderTrail = (data) => {
    state.last.trail = data;
    if (!(data.hours || []).length) emptyState($("trail-cards"), INGEST_COMMAND);
    const hours = data.hours || [];
    const table = $("trail-table");
    table.querySelector("tbody").replaceChildren(...hours.map((h) => {
      const tr = el("tr");
      tr.append(el("td", localTime(h.observed_at)), el("td", fmt(h.temperature_c)), el("td", fmt(h.wind_ms)));
      tr.append(el("td", fmt(h.gust_ms), "opt"), el("td", fmt(h.precip_mm), "opt"));
      tr.append(el("td", h.precip_prob_pct == null ? "—" : `${Math.round(h.precip_prob_pct)}%`, "opt"));
      tr.append(el("td", String(h.score), `score-${h.verdict}`));
      const v = el("td"); v.append(el("span", t(`verdict_${h.verdict}`), `badge ${h.verdict}`)); tr.append(v);
      return tr;
    }));
    table.hidden = hours.length === 0;
    renderChart(hours);
    renderHourCards(hours);

    const best = hours.reduce((a, b) => (b.score > a.score ? b : a), hours[0] || { score: 0 });
    const summary = $("trail-summary"); summary.replaceChildren();
    const card = (label, value, cls) => { const c = el("div", null, `card ${cls || ""}`); c.append(el("div", label, "label"), el("div", value, "value")); return c; };
    const good = hours.filter((h) => h.verdict === "good").length;
    summary.append(
      card(t("trail_height"), `${data.elevation_m} m`),
      card(t("best_hour"), hours.length ? `${localTime(best.observed_at).slice(11)} · ${best.score}` : "—", best.verdict),
      card(t("good_hours"), `${good} / ${hours.length}`),
      card(t("ref_used"), data.reference === "consensus" ? t("ref_consensus") : data.reference),
    );

    const names = data.sources_used || [];
    renderAgreement(data.sources_checked, names);

    const attr = $("trail-attr"); attr.replaceChildren();
    const lastUpdate = data.fetched_until ? `${t("updated_until")} ${localTime(data.fetched_until)} UTC` : "";
    attr.append(attributionBlock(data.attribution, lastUpdate));
  };

  $("trail-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const status = $("trail-status");
    setStatus(status, t("loading"));
    skeleton($("trail-cards"), 3);
    const params = new URLSearchParams({ start: $("trail-start").value + ":00", end: $("trail-end").value + ":00", reference: $("trail-ref").value });
    try {
      const data = await api(`/places/${$("trail-place").value}/hiking?${params}`);
      renderTrail(data);
      setStatus(status, data.hours.length ? `${t("hours_count")}: ${data.hours.length}` : t("no_data_period"));
      if (data.hours.length) toast(t("loaded"), "ok");
    } catch (e) {
      setStatus(status, e.message, true); $("trail-table").hidden = true;
      emptyState($("trail-cards"), null); toast(e.message, "error");
    }
  });

  // ---- air ----
  const loadDistricts = async () => {
    try {
      const ds = await api("/districts");
      $("air-district").replaceChildren(...ds.map((d) => { const o = el("option", d.name); o.value = d.id; return o; }));
      if (!ds.length) setStatus($("air-status"), t("no_districts"));
    } catch (e) { setStatus($("air-status"), `${t("err_districts")}: ${e.message}`, true); }
  };

  const renderAir = (a) => {
    state.last.air = a;
    const v = $("air-verdict");
    v.className = `verdict ${a.verdict}`;
    v.textContent = {go_now: t("verdict_go_now"), wait: t("verdict_wait"), avoid: t("verdict_avoid")}[a.verdict];
    v.hidden = false;
    $("air-table").querySelector("tbody").replaceChildren(...a.steps.map((s) => {
      const tr = el("tr");
      tr.append(el("td", String(s.hours_ahead)), el("td", fmt(s.point)), el("td", `${Math.round(s.p_below_threshold * 100)}%`));
      return tr;
    }));
    $("air-table").hidden = false;
    const attr = $("air-attr"); attr.replaceChildren();
    const known = (a.data_sources || []).map((n) => state.sourceMap[n] || { name: n, title: n, homepage: "" });
    attr.append(attributionBlock(known, `${t("threshold_for")} ${a.profile}: ${a.threshold} µg/m³`));
    setStatus($("air-status"), a.as_of ? `${t("last_update")}: ${localTime(a.as_of)} UTC` : "");
  };

  $("air-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const status = $("air-status");
    setStatus(status, t("loading"));
    try {
      const a = await api(`/advice/${$("air-district").value}?profile=${$("air-profile").value}&hours=${$("air-hours").value}`);
      renderAir(a);
    } catch (e) {
      setStatus(status, e.message, true); $("air-verdict").hidden = true; $("air-table").hidden = true; toast(e.message, "error");
      explainCoverage($("air-district").value);
    }
  });

  // Tells the user how much history a district has, so "not enough data" comes with numbers.
  const explainCoverage = async (districtId) => {
    const box = $("air-coverage"); box.textContent = "";
    if (!districtId) return;
    try {
      const c = await api(`/coverage/${districtId}`);
      const ready = Object.entries(c.ready_for_horizon || {}).filter(([, ok]) => ok).map(([h]) => Number(h));
      const parts = [`${t("cov_pm")}: ${c.pm25_hours} ${t("hours_short")}`, `${t("cov_weather")}: ${c.weather_hours} ${t("hours_short")}`];
      if (ready.length) parts.push(`${t("cov_ready")}: +${Math.max(...ready)} ${t("hours_short")}`);
      else parts.push(t("cov_none_ready"));
      box.textContent = parts.join(" · ");
    } catch (_) { /* coverage is optional */ }
  };

  // ---- source metadata (names, links) from the API, used for attribution ----
  const loadSourceMap = async () => {
    try {
      const list = await api("/sources");
      state.sourceMap = Object.fromEntries(list.map((s) => [s.name, s]));
    } catch (_) { /* attribution falls back to plain names */ }
  };

  // ---- map (Leaflet, OpenStreetMap tiles) ----
  let mapInstance = null;
  const openOnTab = (tab, id) => {
    document.querySelector(`.tab[data-tab="${tab}"]`).click();
    if (tab === "trails") $("trail-place").value = id; else $("air-district").value = id;
  };
  const initMap = async () => {
    if (typeof L === "undefined") { setStatus($("air-status"), "map library not loaded (no internet?)", true); return; }
    mapInstance = L.map("map-canvas", { zoomControl: true }).setView([43.2, 76.95], 10);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 17, attribution: "© OpenStreetMap contributors",
    }).addTo(mapInstance);
    const [places, districts] = await Promise.all([api("/places").catch(() => []), api("/districts").catch(() => [])]);
    const bounds = [];
    const addMarker = (item, kind, tab) => {
      if (item.lat == null || item.lon == null) return;
      const m = L.circleMarker([item.lat, item.lon], {
        radius: kind === "trail" ? 7 : 5, color: kind === "trail" ? "#d0021b" : "#8b8b93",
        weight: 2, fillColor: kind === "trail" ? "#d0021b" : "#121214", fillOpacity: 0.9,
      }).addTo(mapInstance);
      const box = document.createElement("div");
      const title = document.createElement("strong"); title.textContent = item.name; box.append(title);
      const meta = document.createElement("div");
      meta.textContent = `${t(kind === "trail" ? "map_trail" : "map_district")}${item.elevation_m ? ` · ${item.elevation_m} m` : ""}`;
      box.append(meta);
      const btn = document.createElement("button"); btn.className = "map-open"; btn.textContent = t("map_open");
      btn.addEventListener("click", () => openOnTab(tab, item.id));
      box.append(btn);
      m.bindPopup(box);
      bounds.push([item.lat, item.lon]);
    };
    places.filter((p) => p.kind === "trail").forEach((p) => addMarker(p, "trail", "trails"));
    districts.forEach((d) => addMarker(d, "district", "air"));
    if (bounds.length > 1) mapInstance.fitBounds(bounds, { padding: [30, 30] });
  };
  document.querySelector('.tab[data-tab="map"]').addEventListener("click", () => {
    if (!mapInstance) initMap(); else setTimeout(() => mapInstance.invalidateSize(), 50);
  });

  // ---- model quality tab: backtest for every district and four horizons ----
  let modelLoaded = false;
  const loadModel = async () => {
    if (modelLoaded) return;
    const status = $("model-status");
    setStatus(status, t("loading"));
    try {
      const ds = await api("/districts");
      const rows = [];
      for (const d of ds) {
        for (const h of [1, 6, 12, 24]) {
          try {
            const e = await api(`/evaluation/${d.id}?horizon=${h}`);
            rows.push({ name: d.name, ...e });
          } catch (_) { /* district without enough data is skipped */ }
        }
      }
      const tbody = $("model-table").querySelector("tbody");
      if (!rows.length) { emptyState($("model-table").parentElement, INGEST_COMMAND); setStatus(status, ""); return; }
      tbody.replaceChildren(...rows.map((r) => {
        const tr = el("tr");
        const best = Math.min(r.mae_persistence, r.mae_climatology, r.mae_model);
        tr.append(el("td", r.name), el("td", String(r.horizon_h)));
        for (const [key, val] of [["persistence", r.mae_persistence], ["climatology", r.mae_climatology], ["model", r.mae_model]]) {
          const td = el("td", fmt(val, 2));
          if (val === best) td.className = "best";
          tr.append(td);
        }
        return tr;
      }));
      $("model-table").hidden = false;
      setStatus(status, "");
      modelLoaded = true;
    } catch (e) { setStatus(status, e.message, true); toast(e.message, "error"); }
  };
  document.querySelector('.tab[data-tab="model"]').addEventListener("click", loadModel);

  // ---- init ----
  loadPrefs();
  $("lang").value = state.lang; $("theme").value = state.theme;
  applyTheme(); applyLang();
  const w = defaultWindow(); $("trail-start").value = w.start; $("trail-end").value = w.end;
  loadSourceMap().then(() => { if (state.last.air) renderAir(state.last.air); if (state.last.trail) renderTrail(state.last.trail); });
  loadPlaces(); loadDistricts();
})();
