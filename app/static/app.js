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
    document.querySelectorAll("[data-i18n-placeholder]").forEach((n) => { n.placeholder = t(n.dataset.i18nPlaceholder); });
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
    writeParams({ tab: btn.dataset.tab });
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
  // Round the temperature step to 1, 2 or 5 units so ticks land on readable values.
  const niceStep = (span) => {
    const raw = Math.max(span, 4) / 5;
    const pow = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / pow;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow;
  };
  const legendNode = () => {
    const box = el("div", null, "chart-legend");
    box.append(el("span", t("legend_temp"), "lg lg-line"), el("span", t("legend_score"), "lg lg-bar"), el("span", t("legend_hover"), "muted"));
    return box;
  };
  const renderChart = (hours) => {
    const host = $("trail-chart"); host.replaceChildren();
    if (!hours.length) return;
    const narrow = window.matchMedia("(max-width: 719px)").matches;
    const W = narrow ? 420 : 880, H = narrow ? 300 : 340;
    const padL = narrow ? 40 : 56, padR = narrow ? 44 : 70, padT = 18, padB = narrow ? 52 : 54;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const temps = hours.map((h) => h.temperature_c).filter((v) => v != null);
    if (!temps.length) { host.append(el("div", t("no_temp"), "muted")); return; }
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": t("chart_title") });
    const rawMin = Math.min(...temps), rawMax = Math.max(...temps);
    const step = niceStep(rawMax - rawMin);
    const tMin = Math.floor((rawMin - 1) / step) * step, tMax = Math.ceil((rawMax + 1) / step) * step;
    const n = hours.length;
    const x = (i) => padL + (n === 1 ? plotW / 2 : (i * plotW) / (n - 1));
    const yT = (v) => padT + (1 - (v - tMin) / (tMax - tMin)) * plotH;
    const yS = (v) => padT + (1 - v / 100) * plotH;
    // horizontal grid and temperature labels on the left
    for (let v = tMin; v <= tMax + 1e-9; v += step) {
      const y = yT(v);
      const isZero = Math.abs(v) < 1e-9;
      svg.append(svgEl("line", { x1: padL, x2: W - padR, y1: y, y2: y, class: isZero ? "chart-zero" : "chart-grid" }));
      const lbl = svgEl("text", { x: padL - 8, y: y + 4, "text-anchor": "end", class: "chart-tick" });
      lbl.textContent = `${Math.round(v)}°`; svg.append(lbl);
    }
    // score labels on the right, same grid
    [0, 50, 100].forEach((v) => {
      const lbl = svgEl("text", { x: W - padR + 14, y: yS(v) + 4, class: "chart-tick chart-tick-score" });
      lbl.textContent = String(v); svg.append(lbl);
    });
    // score bars behind the line; width scales with the number of hours
    const bw = Math.max(6, Math.min(26, (plotW / n) * 0.55));
    hours.forEach((h, i) => {
      const top = yS(h.score ?? 0);
      svg.append(svgEl("rect", { x: x(i) - bw / 2, y: top, width: bw, height: padT + plotH - top, class: `chart-bar ${h.verdict}` }));
    });
    // temperature line and points; each point has a hover title with the exact values
    const pts = hours.map((h, i) => (h.temperature_c == null ? null : `${x(i)},${yT(h.temperature_c)}`)).filter(Boolean).join(" ");
    if (pts) svg.append(svgEl("polyline", { points: pts, class: "chart-line" }));
    hours.forEach((h, i) => {
      if (h.temperature_c == null) return;
      const c = svgEl("circle", { cx: x(i), cy: yT(h.temperature_c), r: narrow ? 3.5 : 4, class: "chart-dot" });
      const title = svgEl("title");
      title.textContent = `${localTime(h.observed_at).slice(11)} · ${fmt(h.temperature_c)}°C · ${t("col_score")} ${h.score}`;
      c.append(title); svg.append(c);
    });
    // time labels at evenly spaced hours; the date appears under the first label of each new day
    const every = Math.max(1, Math.ceil(n / (narrow ? 4 : 7)));
    let lastDay = null;
    hours.forEach((h, i) => {
      if (i % every !== 0 && i !== n - 1) return;
      const local = localTime(h.observed_at);
      const day = local.slice(0, 10);
      const tl = svgEl("text", { x: x(i), y: padT + plotH + 18, "text-anchor": "middle", class: "chart-tick" });
      tl.textContent = local.slice(11); svg.append(tl);
      if (day !== lastDay) {
        const dl = svgEl("text", { x: x(i), y: padT + plotH + 36, "text-anchor": "middle", class: "chart-tick chart-tick-date" });
        dl.textContent = day.slice(5); svg.append(dl); lastDay = day;
      }
    });
    host.append(svg, legendNode());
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
      const q = readParams();
      if (q.get("district") && ds.some((d) => String(d.id) === q.get("district"))) $("air-district").value = q.get("district");
      if (q.get("tab") === "air" && q.get("district")) $("air-form").requestSubmit();
      if (!ds.length) setStatus($("air-status"), t("no_districts"));
    } catch (e) { setStatus($("air-status"), `${t("err_districts")}: ${e.message}`, true); }
  };

  // ---- what the AI did for this answer: measured facts only, no generated text ----
  const renderAiCard = (a) => {
    const box = $("air-ai");
    if (!a.ai) { box.hidden = true; return; }
    box.hidden = false; box.replaceChildren();
    const models = Object.values(a.ai.model_by_horizon);
    const count = (name) => models.filter((m) => m === name).length;
    const rows = [
      [t("ai_models"), `${t("ai_ridge")}: ${count("linear_ridge")} · ${t("ai_boost")}: ${count("gradient_boosting")} · ${t("ai_fallback")}: ${count("classic_linear")}`],
      [t("ai_cleaned"), `${a.ai.cleaned_hours} ${t("ai_cleaned_unit")}`],
    ];
    if (a.ai.improvement_percent !== null && a.ai.improvement_percent !== undefined) {
      const p = Math.abs(a.ai.improvement_percent);
      const phrase = a.ai.improvement_percent >= 0 ? t("ai_better").replace("{p}", p) : t("ai_worse").replace("{p}", p);
      rows.push([t("ai_vs_classic"), `${phrase} (${fmt(a.ai.mae_ai_chosen, 2)} ${t("ai_vs")} ${fmt(a.ai.mae_classic, 2)} ${t("ai_mae_unit")})`]);
    }
    rows.push([t("ai_method"), t("ai_method_text")]);
    box.append(el("div", t("ai_title"), "block-title"));
    rows.forEach(([k, v]) => { const row = el("div", null, "ai-row"); row.append(el("span", k, "ai-k"), el("span", v, "ai-v")); box.append(row); });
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
    renderBars(a.steps, a.threshold);
    renderAiCard(a);
    const attr = $("air-attr"); attr.replaceChildren();
    const known = (a.data_sources || []).map((n) => state.sourceMap[n] || { name: n, title: n, homepage: "" });
    attr.append(attributionBlock(known, `${t("threshold_for")} ${a.profile}: ${a.threshold} ${t("unit_pm")}`));
    setStatus($("air-status"), a.as_of ? `${t("last_update")}: ${localTime(a.as_of)} UTC` : "");
  };

  $("air-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const status = $("air-status");
    setStatus(status, t("loading"));
    try {
      const a = await api(`/advice/${$("air-district").value}?profile=${$("air-profile").value}&hours=${$("air-hours").value}`);
      renderAir(a);
      writeParams({ tab: "air", district: $("air-district").value, profile: $("air-profile").value, hours: $("air-hours").value });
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
      const choices = list.filter((s) => s.coverage_radius_km);
      $("map-param").replaceChildren(...choices.map((s) => { const o = el("option", s.title); o.value = s.name; return o; }));
      if (choices.some((s) => s.name === "open_meteo_air")) $("map-param").value = "open_meteo_air";
      drawCoverage();
    } catch (_) { /* attribution falls back to plain names */ }
  };

  // ---- map (Leaflet, OpenStreetMap tiles) with a coverage circle for the chosen source ----
  let mapInstance = null, mapItems = [], mapCircles = [];
  const openOnTab = (tab, id) => {
    document.querySelector(`.tab[data-tab="${tab}"]`).click();
    if (tab === "trails") $("trail-place").value = id; else $("air-district").value = id;
  };
  // Draws one circle of the selected source's radius around every marked point.
  // The radius is an approximation (grid cell or assumed station range), so the note under the select says so.
  const drawCoverage = () => {
    if (!mapInstance) return;
    mapCircles.forEach((c) => c.remove()); mapCircles = [];
    const info = state.sourceMap[$("map-param").value];
    const note = $("map-param-note");
    if (!info || !info.coverage_radius_km) { note.textContent = t("map_no_radius"); return; }
    note.textContent = `${info.title}: ${t("map_radius")} ${info.coverage_radius_km} ${t("km")}. ${info.coverage_note || ""}`;
    mapItems.forEach(({ item }) => {
      mapCircles.push(L.circle([item.lat, item.lon], {
        radius: info.coverage_radius_km * 1000, color: "#d0021b", weight: 1,
        fillColor: "#d0021b", fillOpacity: 0.08, interactive: false,
      }).addTo(mapInstance));
    });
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
      mapItems.push({ item, kind });
      bounds.push([item.lat, item.lon]);
    };
    places.filter((p) => p.kind === "trail").forEach((p) => addMarker(p, "trail", "trails"));
    districts.forEach((d) => addMarker(d, "district", "air"));
    if (bounds.length > 1) mapInstance.fitBounds(bounds, { padding: [30, 30] });
    drawCoverage();
  };
  $("map-param").addEventListener("change", drawCoverage);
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
  document.querySelector('.tab[data-tab="model"]').addEventListener("click", () => { loadModel(); loadMlPanel(); });

  // ---- URL state: the open tab and the chosen district/profile can be bookmarked or shared ----
  const readParams = () => new URLSearchParams(location.search);
  const writeParams = (values) => {
    const p = readParams();
    Object.entries(values).forEach(([k, v]) => p.set(k, String(v)));
    history.replaceState(null, "", `?${p.toString()}`);
  };

  const narrowScreen = () => window.matchMedia("(max-width: 719px)").matches;
  // ---- air: probability bars per hour, so the next hours can be read at a glance ----
  const renderBars = (steps, threshold) => {
    const host = $("air-bars"); host.replaceChildren();
    if (!steps || !steps.length) { host.hidden = true; return; }
    host.hidden = false;
    host.append(el("div", `${t("bars_title")} · ${t("threshold_for")} ${threshold} ${t("unit_pm")}`, "block-title"));
    const row = el("div", null, "bars-row");
    steps.forEach((s) => {
      const p = Math.round(s.p_below_threshold * 100);
      const col = el("div", null, "bar-col");
      const track = el("div", null, "bar-track");
      const fill = el("div", null, `bar-fill-col ${s.p_below_threshold >= 0.5 ? "good" : "poor"}`);
      fill.style.height = `${Math.max(p, 2)}%`;
      fill.title = `+${s.hours_ahead} h: ${p}% · PM2.5 ${fmt(s.point)} µg/m³`;
      track.append(fill);
      // on phones only every third hour is labelled, so the labels do not collide
      const label = narrowScreen() && s.hours_ahead % 3 !== 0 ? "" : `+${s.hours_ahead} ${t("hours_short")}`;
      col.append(el("span", `${p}%`, "bar-val"), track, el("span", label, "bar-hour"));
      row.append(col);
    });
    host.append(row, el("div", t("bars_hint"), "muted chart-legend"));
  };

  // ---- header: how old the newest data is, and how many sources are healthy ----
  const loadFreshness = async () => {
    const chip = $("fresh");
    try {
      const rows = await api("/status");
      const ok = rows.filter((r) => r.state === "ok");
      const latest = ok.map((r) => r.last_success).filter(Boolean).sort().pop();
      if (!latest) { chip.textContent = t("fresh_none"); chip.className = "chip warn"; }
      else {
        const mins = Math.max(0, Math.round((Date.now() - new Date(latest.slice(0, 23) + "Z").getTime()) / 60000));
        const age = mins < 60 ? `${mins} ${t("min")}` : `${Math.round(mins / 60)} ${t("hours_short")}`;
        chip.textContent = `${t("fresh_label")}: ${age} · ${ok.length}/${rows.length} ${t("sources_ok")}`;
        chip.className = `chip ${mins < 180 ? "ok" : "warn"}`;
      }
    } catch (_) { chip.textContent = t("net_error"); chip.className = "chip warn"; }
    setTimeout(loadFreshness, 60000);
  };

  // ---- machine learning panel on the model tab: model comparison and suspicious values per district ----
  const mlRow = (cells, head = false) => {
    const tr = document.createElement("tr");
    cells.forEach((c) => { const td = document.createElement(head ? "th" : "td"); td.textContent = c; tr.append(td); });
    return tr;
  };
  const loadMlPanel = async () => {
    const cmp = $("ml-compare"), an = $("anomalies");
    if (!cmp || !an) return;
    let ds = [];
    try { ds = await api("/districts"); } catch (_) { return; }
    const tbl = el("table", null, "data-table");
    tbl.append(mlRow([t("ml_district"), t("ml_chosen"), "MAE " + t("ml_lin_lags"), "MAE " + t("ml_boost_short"), "MAE " + t("ml_current"),
      "MAE " + t("persistence_word"), "MAE " + t("climatology_word"), t("ml_note")], true));
    const anomTbl = el("table", null, "data-table");
    anomTbl.append(mlRow([t("ml_district"), t("anom_flagged"), t("anom_stuck"), t("anom_spike"), t("anom_isolated")], true));
    for (const d of ds) {
      try {
        const r = await api(`/ml/compare/${d.id}?horizon=6`);
        const m = r.mae;
        tbl.append(mlRow([d.name, r.chosen === "gradient_boosting" ? t("ml_boost") : t("ml_linear"),
          fmt(m.linear_ridge, 2), fmt(m.gradient_boosting, 2), fmt(r.mae_advice_model, 2),
          fmt(m.persistence, 2), fmt(m.climatology, 2),
          r.chosen === "gradient_boosting" ? t("ml_note_boost") : t("ml_note_linear")]));
      } catch (e) { tbl.append(mlRow([d.name, t("ml_too_little"), "", "", "", "", "", ""])); }
      try {
        const a = await api(`/ml/anomalies/${d.id}`);
        anomTbl.append(mlRow([d.name, String(a.flagged), String(a.by_reason.stuck || 0),
          String(a.by_reason.spike || 0), String(a.by_reason.isolated || 0)]));
      } catch (e) { anomTbl.append(mlRow([d.name, t("ml_too_little"), "", "", ""])); }
    }
    cmp.replaceChildren(tbl); an.replaceChildren(anomTbl);
  };

  // ---- init ----
  loadPrefs();
  $("lang").value = state.lang; $("theme").value = state.theme;
  applyTheme(); applyLang();
  const q0 = readParams();
  if (q0.get("profile")) $("air-profile").value = q0.get("profile");
  if (q0.get("hours")) $("air-hours").value = q0.get("hours");
  const w = defaultWindow(); $("trail-start").value = w.start; $("trail-end").value = w.end;
  loadSourceMap().then(() => { if (state.last.air) renderAir(state.last.air); if (state.last.trail) renderTrail(state.last.trail); });
  loadPlaces().then(() => { if ($("trail-place").options.length) $("trail-form").requestSubmit(); });
  loadDistricts();
  loadFreshness();
  if (q0.get("tab")) document.querySelector(`.tab[data-tab="${q0.get("tab")}"]`)?.click();
})();
