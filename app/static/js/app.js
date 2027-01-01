import { renderSpotCard } from "./components/SpotCard.js?v=20261227a";
import { escapeHtml, formatDurationHHMM, nextAlertStatus } from "./utils.js?v=20261227a";

const LAYOUT_STORAGE_KEY = "windplaner_layout_v1";
const DEFAULT_MODULE_ORDER = ["trip-advisor", "recommendations", "spot-board"];
const DEFAULT_CONTROL_ORDER = [
  "region-filter",
  "add-spot",
  "sync-live",
  "recommendations",
  "traffic",
];
const DEFAULT_CONTROL_TEXTS = {
  "filter-all": "Alle",
  "filter-ostsee": "Ostsee",
  "filter-nordsee": "Nordsee",
  "add-spot": "+ Spot",
  "sync-live": "Live-Daten abrufen",
  recommendations: "Empfehlungen",
  traffic: "Verkehr",
};

const AVAILABLE_THEMES = [
  "travel-buddy",
  "nautik",
  "nordlicht-dark",
  "indigo-pastel",
  "ticket-dark",
  "travel-glass",
];
const THEME_LABELS = {
  "travel-buddy": "Wind & Travel Buddy",
  nautik: "Nautik / Cockpit",
  "nordlicht-dark": "Nordlicht Dark",
  "indigo-pastel": "Indigo Pastel",
  "ticket-dark": "Ticket Dark",
  "travel-glass": "Travel Glass",
};

function createDefaultLayout() {
  return {
    theme: "travel-buddy",
    moduleOrder: [...DEFAULT_MODULE_ORDER],
    moduleVisible: {
      "trip-advisor": true,
      recommendations: false,
      "spot-board": true,
    },
    trafficVisible: true,
    controlOrder: [...DEFAULT_CONTROL_ORDER],
    controlVisible: {
      "region-filter": true,
      "add-spot": true,
      "sync-live": true,
      recommendations: true,
      traffic: true,
    },
    controlTexts: { ...DEFAULT_CONTROL_TEXTS },
    controlSizes: {},
    controlSizesVersion: 2,
    spotSort: "manual",
    spotOrder: [],
    spotPrefs: {},
  };
}

function loadLayoutConfig() {
  const defaults = createDefaultLayout();
  try {
    const raw = window.localStorage.getItem(LAYOUT_STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    const order = Array.isArray(parsed.moduleOrder)
      ? parsed.moduleOrder.filter((id) => DEFAULT_MODULE_ORDER.includes(id))
      : [];
    DEFAULT_MODULE_ORDER.forEach((id) => {
      if (!order.includes(id)) order.push(id);
    });
    const controlOrder = Array.isArray(parsed.controlOrder)
      ? parsed.controlOrder.filter((id) => DEFAULT_CONTROL_ORDER.includes(id))
      : [];
    DEFAULT_CONTROL_ORDER.forEach((id) => {
      if (!controlOrder.includes(id)) controlOrder.push(id);
    });
    const isV2 = parsed.controlSizesVersion === 2;
    const rawSpotPrefs =
      parsed.spotPrefs && typeof parsed.spotPrefs === "object"
        ? parsed.spotPrefs
        : {};
    const spotPrefs = isV2
      ? rawSpotPrefs
      : Object.fromEntries(
          Object.entries(rawSpotPrefs).map(([k, v]) => {
            if (!v || typeof v !== "object") return [k, v];
            const { liveVisible: _drop, ...rest } = v;
            return [k, rest];
          })
        );

    const loaded = {
      theme: AVAILABLE_THEMES.includes(parsed.theme)
        ? parsed.theme
        : defaults.theme,
      moduleOrder: order,
      moduleVisible: {
        ...defaults.moduleVisible,
        ...(parsed.moduleVisible || {}),
      },
      trafficVisible:
        parsed.trafficVisible !== undefined
          ? Boolean(parsed.trafficVisible)
          : defaults.trafficVisible,
      controlOrder,
      controlVisible: {
        ...defaults.controlVisible,
        ...(parsed.controlVisible || {}),
      },
      controlTexts: {
        ...defaults.controlTexts,
        ...(parsed.controlTexts || {}),
      },
      controlSizes:
        isV2 && parsed.controlSizes && typeof parsed.controlSizes === "object"
          ? parsed.controlSizes
          : {},
      controlSizesVersion: 2,
      spotSort:
        typeof parsed.spotSort === "string"
          ? parsed.spotSort
          : defaults.spotSort,
      spotOrder: Array.isArray(parsed.spotOrder)
        ? parsed.spotOrder.map(Number).filter((n) => !Number.isNaN(n))
        : [],
      spotPrefs,
    };
    if (!isV2) {
      saveLayoutConfig(loaded);
    }
    return loaded;
  } catch {
    return defaults;
  }
}

function saveLayoutConfig(layout) {
  try {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(layout));
  } catch (err) {
    console.warn("Layout konnte nicht in localStorage gespeichert werden:", err);
  }
}

const state = {
  region: "",
  startDate: "",
  maxNights: 2,
  minSessionHours: 2,
  openTrafficRegion: "",
  layoutEditMode: false,
  layout: loadLayoutConfig(),
  board: null,
  liveRec: null,
  cardUi: new Map(),
  spotAi: {
    open: false,
    coverage: null,
    suggestions: [],
    shownNames: [],
    selectedName: "",
  },
};

const boardEl = document.getElementById("spot-board");
const timestampEl = document.getElementById("board-timestamp");
const recPanelEl = document.getElementById("recommendations-panel");
const recListEl = document.getElementById("recommendations-list");
const workbenchFormEl = document.getElementById("workbench-form");
const workbenchResultEl = document.getElementById("workbench-result");
const workbenchErrorEl = document.getElementById("workbench-error");
const wbRegionEl = document.getElementById("wb-region");
const wbMaxNightsEl = document.getElementById("wb-max-nights");
const wbPromptVersionEl = document.getElementById("wb-prompt-version");
const wbTemperatureEl = document.getElementById("wb-temperature");
const syncBannerEl = document.getElementById("sync-status-banner");
const syncAllBtn = document.getElementById("sync-live-btn");
const tripAdvisorEl = document.getElementById("trip-advisor-card");
const layoutRootEl = document.getElementById("layout-modules-root");
const layoutToolbarEl = document.getElementById("layout-toolbar");
const layoutToggleBtn = document.getElementById("toggle-layout-mode-btn");
const themeSelectEl = document.getElementById("theme-select");
const topbarControlsEl = document.getElementById("topbar-controls");
const spotSortSelectEl = document.getElementById("spot-sort-select");
const spotCountLabelEl = document.getElementById("spot-count-label");
const spotModalEl = document.getElementById("spot-modal");
const spotModalCardEl = spotModalEl?.querySelector(".modal-card") || null;
const spotModalTitleEl = document.getElementById("spot-modal-title");
const spotFormEl = document.getElementById("spot-form");
const spotFormErrorEl = document.getElementById("spot-form-error");
const lookupFeedbackEl = document.getElementById("lookup-feedback");
const deleteSpotModalBtn = document.getElementById("delete-spot-modal-btn");

const spotAiToggleBarEl = document.getElementById("spot-ai-toggle-bar");
const toggleSpotAiBtn = document.getElementById("toggle-spot-ai-btn");
const spotAiPanelEl = document.getElementById("spot-ai-panel");
const spotAiCoverageEl = document.getElementById("spot-ai-coverage");
const aiSpotRegionEl = document.getElementById("ai-spot-region");
const aiSpotMaxDriveEl = document.getElementById("ai-spot-max-drive");
const aiSpotPreferenceEl = document.getElementById("ai-spot-preference");
const aiSpotFocusGapsEl = document.getElementById("ai-spot-focus-gaps");
const aiSpotBusOnlyEl = document.getElementById("ai-spot-bus-only");
const aiSpotNoFerryEl = document.getElementById("ai-spot-no-ferry");
const aiSpotExcludeShownEl = document.getElementById("ai-spot-exclude-shown");
const aiSpotExcludeLabelEl = document.getElementById("ai-spot-exclude-label");
const runSpotSuggestBtn = document.getElementById("run-spot-suggest-btn");
const spotAiMetaEl = document.getElementById("spot-ai-meta");
const spotAiErrorEl = document.getElementById("spot-ai-error");
const spotAiResultsEl = document.getElementById("spot-ai-results");

const fieldId = document.getElementById("spot-field-id");
const fieldName = document.getElementById("spot-field-name");
const fieldRegion = document.getElementById("spot-field-region");
const fieldDrive = document.getElementById("spot-field-drive");
const fieldDirs = document.getElementById("spot-field-dirs");
const fieldKnots = document.getElementById("spot-field-knots");
const fieldLat = document.getElementById("spot-field-lat");
const fieldLon = document.getElementById("spot-field-lon");
const fieldOvernightName = document.getElementById("spot-field-overnight-name");
const fieldOvernightInfo = document.getElementById("spot-field-overnight-info");
const fieldBus = document.getElementById("spot-field-bus");

function setSpotAiPanelOpen(open) {
  state.spotAi.open = Boolean(open);
  if (spotAiPanelEl) {
    spotAiPanelEl.hidden = !state.spotAi.open;
  }
  if (spotModalCardEl) {
    spotModalCardEl.classList.toggle("is-ai-open", state.spotAi.open);
  }
  if (toggleSpotAiBtn) {
    toggleSpotAiBtn.setAttribute(
      "aria-expanded",
      state.spotAi.open ? "true" : "false"
    );
    const labelEl = toggleSpotAiBtn.querySelector("span");
    if (labelEl) {
      labelEl.textContent = state.spotAi.open
        ? "KI-Vorschläge ausblenden"
        : "KI-Vorschläge";
    }
  }
}

function hideSpotAiError() {
  if (spotAiErrorEl) {
    spotAiErrorEl.hidden = true;
    spotAiErrorEl.textContent = "";
  }
}

function showSpotAiError(message) {
  if (!spotAiErrorEl) return;
  spotAiErrorEl.textContent = message;
  spotAiErrorEl.hidden = false;
}

function renderSpotCoverage(coverage) {
  if (!spotAiCoverageEl) return;
  if (!coverage || !Array.isArray(coverage.directions)) {
    spotAiCoverageEl.innerHTML = `<div class="muted-text">Keine Windrichtungs-Analyse verfügbar.</div>`;
    return;
  }

  const pillsMarkup = coverage.directions
    .map((item) => {
      const statusCls =
        item.status === "gap"
          ? "is-gap"
          : item.status === "low"
            ? "is-low"
            : "is-good";
      const statusLabel =
        item.status === "gap"
          ? "Lücke (kein dedizierter Spot)"
          : item.status === "low"
            ? "Schwach abgedeckt"
            : "Gut abgedeckt";
      const countText =
        item.total_count > item.specific_count
          ? `${item.specific_count}+`
          : String(item.specific_count);
      const titleText = `${item.direction}: ${item.specific_count} dediziert (${item.total_count} inkl. ALL) · ${statusLabel}`;
      return `
        <span class="coverage-pill ${statusCls}" title="${escapeHtml(titleText)}">
          <span class="coverage-dir">${escapeHtml(item.direction)}</span>
          <span class="coverage-count">${escapeHtml(countText)}</span>
        </span>
      `;
    })
    .join("");

  spotAiCoverageEl.innerHTML = `
    <div class="spot-coverage-head">
      <span class="spot-coverage-title">Windrichtungs-Abdeckung</span>
      <span class="spot-coverage-legend">Zahl = dedizierte Spots · + inkl. ALL</span>
    </div>
    <div class="coverage-pills" role="list" aria-label="Abdeckung je Windrichtung">
      ${pillsMarkup}
    </div>
    <div class="coverage-summary">${escapeHtml(coverage.gap_summary || "")}</div>
  `;
}

function renderSpotSuggestions() {
  if (!spotAiResultsEl) return;
  const items = state.spotAi.suggestions || [];
  if (!items.length) {
    spotAiResultsEl.innerHTML = "";
    return;
  }

  spotAiResultsEl.innerHTML = items
    .map((item, idx) => {
      const regionLabel = item.region === "ostsee" ? "Ostsee" : "Nordsee";
      const busLabel = item.bus_overnight_ok ? "Bus ok" : "Tagestrip";
      const driveLabel = `~${formatDurationHHMM(item.estimated_drive_minutes_from_hh)} h ab HH`;
      const isSelected = state.spotAi.selectedName === item.name;
      const gapBadge =
        Array.isArray(item.fills_wind_gaps) && item.fills_wind_gaps.length
          ? `<span class="ai-spot-gap-badge">Schließt Lücke: ${escapeHtml(item.fills_wind_gaps.join(", "))}</span>`
          : "";
      const ferryTag = item.requires_ferry
        ? `<span class="ai-spot-ferry-tag">Fähre / Autozug</span>`
        : "";
      const busInfoText =
        item.bus_overnight_info ||
        (item.bus_overnight_ok
          ? "Stellplatz-/Camping-Situation vor Ort prüfen."
          : "Kein Stellplatz im Umkreis von ~20 Min. bekannt – eher als Tagestrip geeignet.");
      const busInfoCls = item.bus_overnight_ok ? "is-ok" : "is-day-only";
      const campsiteMarkup = item.nearby_campsite_name
        ? `
            <div class="ai-spot-campsite-row">
              <span>Stellplatz-Tipp: <strong>${escapeHtml(item.nearby_campsite_name)}</strong></span>
              <button
                type="button"
                class="ai-copy-btn"
                data-copy-text="${escapeHtml(item.nearby_campsite_name)}"
                title="Für Stellplatz-App kopieren"
              >Kopieren</button>
            </div>
          `
        : "";
      return `
        <article class="ai-spot-card${isSelected ? " is-selected" : ""}">
          <div class="ai-spot-card-head">
            <div class="ai-spot-title-wrap">
              <strong class="ai-spot-name">${escapeHtml(item.name)}</strong>
              <span class="region-tag">${escapeHtml(regionLabel)}</span>
            </div>
            ${gapBadge}
          </div>
          <div class="ai-spot-char">${escapeHtml(item.spot_character || "")}</div>
          <div class="ai-spot-meta">
            <span>${escapeHtml(driveLabel)}</span>
            <span>Rtg: ${escapeHtml(item.best_wind_dirs)}</span>
            <span>ab ${item.min_knots} kn</span>
            <span>${escapeHtml(busLabel)}</span>
            ${ferryTag}
          </div>
          <p class="ai-spot-reason">${escapeHtml(item.why_it_fits || "")}</p>
          <div class="ai-spot-bus-info ${busInfoCls}">
            <div><strong>Bus / Stellplatz:</strong> ${escapeHtml(busInfoText)}</div>
            ${campsiteMarkup}
          </div>
          <button
            type="button"
            class="ai-spot-apply-btn${isSelected ? " is-selected" : ""}"
            data-apply-suggestion="${idx}"
          >
            ${isSelected ? "Übernommen – nochmal prüfen" : "In Formular übernehmen"}
          </button>
        </article>
      `;
    })
    .join("");
}

function updateExcludeShownLabel() {
  if (!aiSpotExcludeLabelEl) return;
  const count = state.spotAi.shownNames.length;
  aiSpotExcludeLabelEl.textContent =
    count > 0
      ? `Bereits gezeigte ausschließen (${count})`
      : "Bereits gezeigte ausschließen";
}

function resetSpotAiState() {
  state.spotAi.suggestions = [];
  state.spotAi.shownNames = [];
  state.spotAi.selectedName = "";
  if (aiSpotExcludeShownEl) aiSpotExcludeShownEl.checked = false;
  updateExcludeShownLabel();
  hideSpotAiError();
  if (spotAiMetaEl) spotAiMetaEl.textContent = "";
  if (spotAiResultsEl) spotAiResultsEl.innerHTML = "";
}

async function fetchSpotCoverage() {
  if (!spotAiCoverageEl) return;
  const params = new URLSearchParams();
  const reg = aiSpotRegionEl?.value || "";
  if (reg) params.set("region", reg);
  const query = params.toString() ? `?${params.toString()}` : "";

  try {
    const res = await fetch(`/spots/coverage${query}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(formatApiErrorDetail(data.detail, res.status));
    }
    state.spotAi.coverage = data;
    renderSpotCoverage(data);
  } catch (err) {
    spotAiCoverageEl.innerHTML = `<div class="muted-text">Abdeckung konnte nicht geladen werden: ${escapeHtml(err.message)}</div>`;
  }
}

async function requestSpotSuggestions() {
  hideSpotAiError();
  const excludeShown = Boolean(aiSpotExcludeShownEl?.checked);
  if (!excludeShown) {
    state.spotAi.selectedName = "";
  }

  const prevText = runSpotSuggestBtn?.textContent || "";
  if (runSpotSuggestBtn) {
    runSpotSuggestBtn.disabled = true;
    runSpotSuggestBtn.textContent = "Suche Spots...";
  }
  if (spotAiMetaEl) spotAiMetaEl.textContent = "";

  const regionVal = aiSpotRegionEl?.value || "";
  const maxDriveRaw = aiSpotMaxDriveEl?.value || "";
  const prefVal = (aiSpotPreferenceEl?.value || "").trim();

  const payload = {
    region: regionVal || null,
    max_drive_minutes: maxDriveRaw ? Number(maxDriveRaw) : null,
    bus_overnight_only: Boolean(aiSpotBusOnlyEl?.checked),
    no_ferry: Boolean(aiSpotNoFerryEl?.checked),
    focus_gaps: Boolean(aiSpotFocusGapsEl?.checked),
    preference: prefVal || null,
    exclude_names: excludeShown ? state.spotAi.shownNames : [],
    count: 4,
  };

  try {
    const res = await fetch("/spots/suggest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(formatApiErrorDetail(data.detail, res.status));
    }
    if (data.coverage) {
      state.spotAi.coverage = data.coverage;
      renderSpotCoverage(data.coverage);
    }
    const items = Array.isArray(data.suggestions) ? data.suggestions : [];
    state.spotAi.suggestions = items;
    if (excludeShown) {
      items.forEach((item) => {
        if (item.name && !state.spotAi.shownNames.includes(item.name)) {
          state.spotAi.shownNames.push(item.name);
        }
      });
    } else {
      state.spotAi.shownNames = items.map((item) => item.name).filter(Boolean);
    }
    updateExcludeShownLabel();
    renderSpotSuggestions();

    if (!items.length) {
      showSpotAiError(
        "Keine neuen passenden Spots für diese Filter gefunden. Lockere z. B. die max. Fahrzeit oder den Wunschtext."
      );
    } else if (spotAiMetaEl) {
      const parts = [];
      if (data.model_name) parts.push(data.model_name);
      if (data.latency_s !== null && data.latency_s !== undefined) {
        parts.push(`${data.latency_s} s`);
      }
      spotAiMetaEl.textContent = parts.join(" · ");
    }
  } catch (err) {
    showSpotAiError(`KI-Vorschläge fehlgeschlagen: ${err.message}`);
  } finally {
    if (runSpotSuggestBtn) {
      runSpotSuggestBtn.disabled = false;
      runSpotSuggestBtn.textContent = prevText;
    }
  }
}

async function applySpotSuggestion(index) {
  const item = state.spotAi.suggestions[index];
  if (!item) return;

  fieldName.value = item.name || "";
  fieldRegion.value = item.region || "ostsee";
  fieldDirs.value = item.best_wind_dirs || "";
  fieldKnots.value = String(item.min_knots ?? 12);
  fieldBus.checked = Boolean(item.bus_overnight_ok);
  fieldLat.value = "";
  fieldLon.value = "";
  fieldDrive.value = item.estimated_drive_minutes_from_hh
    ? String(item.estimated_drive_minutes_from_hh)
    : "";
  if (fieldOvernightName) {
    fieldOvernightName.value = item.nearby_campsite_name || "";
  }
  if (fieldOvernightInfo) {
    fieldOvernightInfo.value = item.bus_overnight_info || "";
  }

  state.spotAi.selectedName = item.name;
  renderSpotSuggestions();
  spotFormEl?.scrollIntoView({ behavior: "smooth", block: "nearest" });

  await lookupSpotDriveTime();
}

function toggleSpotAiPanel() {
  const nextOpen = !state.spotAi.open;
  setSpotAiPanelOpen(nextOpen);
  if (nextOpen) {
    fetchSpotCoverage();
  }
}

function openSpotModal(spot = null) {
  if (!spotModalEl) return;
  spotFormErrorEl.hidden = true;
  spotFormErrorEl.textContent = "";
  lookupFeedbackEl.textContent =
    "Ermittelt Koordinaten und PKW-Fahrzeit ab Hamburg automatisch.";
  resetSpotAiState();
  setSpotAiPanelOpen(false);

  if (spot) {
    spotModalTitleEl.textContent = "Spot bearbeiten";
    fieldId.value = String(spot.id);
    fieldName.value = spot.name || "";
    fieldRegion.value = spot.region || "ostsee";
    fieldDrive.value = spot.drive_minutes_from_hh ?? "";
    fieldDirs.value = spot.best_wind_dirs || "";
    fieldKnots.value = spot.min_knots ?? 12;
    fieldLat.value = spot.latitude ?? "";
    fieldLon.value = spot.longitude ?? "";
    if (fieldOvernightName) fieldOvernightName.value = spot.overnight_spot_name || "";
    if (fieldOvernightInfo) fieldOvernightInfo.value = spot.overnight_spot_info || "";
    fieldBus.checked = Boolean(spot.bus_overnight_ok);
    deleteSpotModalBtn.hidden = false;
    if (spotAiToggleBarEl) spotAiToggleBarEl.hidden = true;
  } else {
    spotModalTitleEl.textContent = "Neuen Spot hinzufügen";
    fieldId.value = "";
    fieldName.value = "";
    fieldRegion.value = state.region || "ostsee";
    fieldDrive.value = "";
    fieldDirs.value = "SW, S, W";
    fieldKnots.value = "12";
    fieldLat.value = "";
    fieldLon.value = "";
    if (fieldOvernightName) fieldOvernightName.value = "";
    if (fieldOvernightInfo) fieldOvernightInfo.value = "";
    fieldBus.checked = true;
    deleteSpotModalBtn.hidden = true;
    if (aiSpotRegionEl) aiSpotRegionEl.value = state.region || "";
    if (spotAiToggleBarEl) spotAiToggleBarEl.hidden = false;
  }
  spotModalEl.hidden = false;
  fieldName.focus();
}

function closeSpotModal() {
  if (spotModalEl) {
    spotModalEl.hidden = true;
  }
}

async function lookupSpotDriveTime() {
  const query = fieldName.value.trim();
  const latVal = fieldLat.value.trim();
  const lonVal = fieldLon.value.trim();
  if (!query && (!latVal || !lonVal)) {
    lookupFeedbackEl.textContent = "Bitte zuerst einen Spot-Namen eingeben.";
    return;
  }

  const btn = document.getElementById("lookup-spot-btn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Suche...";
  }
  lookupFeedbackEl.textContent = "Ermittle Koordinaten und Fahrzeit ab Hamburg...";

  const params = new URLSearchParams();
  if (query) params.set("query", query);
  if (fieldRegion?.value) params.set("region", fieldRegion.value);
  if (latVal && lonVal) {
    params.set("latitude", latVal);
    params.set("longitude", lonVal);
  }

  try {
    const res = await fetch(`/spots/lookup?${params.toString()}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    fieldLat.value = data.latitude;
    fieldLon.value = data.longitude;
    fieldDrive.value = data.drive_minutes_from_hh;
    if (!fieldId.value && data.suggested_region) {
      fieldRegion.value = data.suggested_region;
    }
    const sourceLabel =
      data.routing_source === "osrm" ? "OSRM-Route" : "Schätzung";
    lookupFeedbackEl.textContent = `Gefunden: ${data.resolved_name} (${formatDurationHHMM(data.drive_minutes_from_hh)} h / ${data.distance_km_from_hh} km ab HH, ${sourceLabel}).`;
  } catch (err) {
    lookupFeedbackEl.textContent = `Automatische Ermittlung fehlgeschlagen: ${err.message}`;
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Fahrzeit ermitteln";
    }
  }
}

async function deleteSpotById(spotId, spotName) {
  const confirmed = window.confirm(
    `Spot "${spotName}" wirklich löschen? Zugehörige Prognosen werden ebenfalls entfernt.`
  );
  if (!confirmed) return;

  try {
    const res = await fetch(`/spots/${spotId}`, { method: "DELETE" });
    if (!res.ok && res.status !== 204) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    state.cardUi.delete(spotId);
    closeSpotModal();
    showSyncBanner(`Spot "${spotName}" wurde gelöscht.`, "success");
    await Promise.all([fetchBoard(), fetchLiveRecommendation()]);
  } catch (err) {
    showSyncBanner(`Spot konnte nicht gelöscht werden: ${err.message}`, "error");
  }
}

function formatShortDatePill(dateStr) {
  if (!dateStr || dateStr.length < 10) return dateStr || "";
  const dt = new Date(`${dateStr}T12:00:00`);
  if (Number.isNaN(dt.getTime())) return dateStr;
  const days = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
  return `${days[dt.getDay()]} ${String(dt.getDate()).padStart(2, "0")}.`;
}

function renderRankedSpotBox(evaluation, rank) {
  const isWinner = rank === 1;
  const daysWord = evaluation.consecutive_wind_days === 1 ? "Tag" : "Tage";
  const roundTripHHMM = formatDurationHHMM(evaluation.round_trip_minutes);
  const ratioStr = evaluation.wind_to_drive_ratio
    ? ` · Faktor ${evaluation.wind_to_drive_ratio.toFixed(1).replace(".", ",")}x`
    : "";
  const regionLabel = evaluation.region === "ostsee" ? "Ostsee" : "Nordsee";
  const windowText = evaluation.best_window_label || "";
  const tripModeLine = evaluation.stay_overnight
    ? `${evaluation.recommended_nights} ${evaluation.recommended_nights === 1 ? "Nacht" : "Nächte"} Bus`
    : "Tagestrip";

  const jumpDate =
    evaluation.best_window_dates && evaluation.best_window_dates.length
      ? evaluation.best_window_dates[0]
      : "";

  return `
    <div
      class="coast-box is-clickable ${isWinner ? "is-winner" : ""}"
      role="button"
      tabindex="0"
      data-jump-spot-id="${evaluation.spot_id}"
      data-jump-date="${escapeHtml(jumpDate)}"
      title="Zur Spot-Vorhersage springen"
    >
      <div class="coast-box-header">
        <span class="rank-label">${isWinner ? "#1 Empfohlen" : `#${rank}`} · ${escapeHtml(regionLabel)}</span>
        <span class="rank-trip-tag">
          <span>${escapeHtml(windowText)}</span>
          <span class="rank-trip-sub">${escapeHtml(tripModeLine)}</span>
        </span>
      </div>
      <div class="coast-box-spot">${escapeHtml(evaluation.spot_name)}</div>
      <div class="coast-box-meta">
        ab ${escapeHtml(formatShortDatePill(jumpDate))} (${evaluation.consecutive_wind_days} ${daysWord}) · ${evaluation.total_wind_hours} Std. Wind / ${roundTripHHMM} h Fahrt${ratioStr} · bis ${evaluation.max_wind_knots} kn ${escapeHtml(evaluation.dominant_wind_dir || "")}
      </div>
    </div>
  `;
}

function renderTrafficStrip(trafficByRegion) {
  if (!state.layout.trafficVisible) return "";
  if (!trafficByRegion) return "";
  const regions = [
    { key: "ostsee", label: "Ostsee (A1)" },
    { key: "nordsee", label: "Nordsee (A7/A23)" },
  ];

  const chips = regions
    .map(({ key, label }) => {
      const info = trafficByRegion[key];
      if (!info) return "";
      let statusCls = "is-muted";
      let statusText = "nicht geloggt";
      if (info.status === "ok") {
        statusCls = "is-ok";
        statusText = "Freie Fahrt";
      } else if (info.status === "warning") {
        statusCls = "is-warn";
        statusText = `${info.warning_count} ${info.warning_count === 1 ? "Warnung" : "Warnungen"}`;
      } else if (info.status === "closure") {
        statusCls = "is-closure";
        statusText = `${info.closure_count} ${info.closure_count === 1 ? "Sperrung" : "Sperrungen"}`;
      }
      const isSelected = state.openTrafficRegion === key ? " is-open" : "";
      return `
        <button
          type="button"
          class="traffic-chip ${statusCls}${isSelected}"
          data-traffic-region="${key}"
          title="Verkehrsmeldungen anzeigen"
        >
          <span>${escapeHtml(label)}:</span>
          <strong>${escapeHtml(statusText)}</strong>
        </button>
      `;
    })
    .join("");

  let detailsMarkup = "";
  if (state.openTrafficRegion && trafficByRegion[state.openTrafficRegion]) {
    const activeInfo = trafficByRegion[state.openTrafficRegion];
    const alerts = activeInfo.alerts || [];
    if (!alerts.length) {
      detailsMarkup = `
        <div class="traffic-details">
          <div class="muted-text">${
            activeInfo.status === "nicht geloggt"
              ? "Noch keine Verkehrsdaten abgerufen - klicke auf Live-Daten abrufen."
              : "Aktuell keine Sperrungen oder Warnungen im Korridor ab Hamburg."
          }</div>
        </div>
      `;
    } else {
      detailsMarkup = `
        <div class="traffic-details">
          ${alerts
            .map(
              (a) => `
                <div class="traffic-alert-row">
                  <span class="traffic-cat-tag ${a.category === "closure" || a.is_blocked ? "is-closure" : "is-warn"}">
                    ${escapeHtml(a.road_id)} · ${a.category === "closure" || a.is_blocked ? "Sperrung" : "Warnung"}
                  </span>
                  <div class="traffic-alert-text">
                    <strong>${escapeHtml(a.title)}</strong>
                    ${a.subtitle ? ` — ${escapeHtml(a.subtitle)}` : ""}
                    ${a.description ? `<div class="muted-text">${escapeHtml(a.description)}</div>` : ""}
                  </div>
                </div>
              `
            )
            .join("")}
        </div>
      `;
    }
  }

  return `
    <div class="traffic-strip">
      <div class="traffic-strip-row">
        <span class="traffic-strip-label">Autobahn ab HH</span>
        <div class="traffic-chips">${chips}</div>
      </div>
      ${detailsMarkup}
    </div>
  `;
}

function renderTripAdvisor() {
  if (!tripAdvisorEl) return;
  const rec = state.liveRec;
  if (!rec) {
    tripAdvisorEl.innerHTML = `<div class="muted-text">Keine Live-Auswertung verfügbar.</div>`;
    return;
  }

  const dayPills = [
    `<button type="button" class="trip-day-pill ${!state.startDate ? "is-active" : ""}" data-trip-date="">Bestes Fenster</button>`,
    ...(rec.available_dates || []).map(
      (d) =>
        `<button type="button" class="trip-day-pill ${state.startDate === d ? "is-active" : ""}" data-trip-date="${escapeHtml(d)}">ab ${escapeHtml(formatShortDatePill(d))}</button>`
    ),
  ].join("");

  const nightsOptions = [0, 1, 2, 3]
    .map((n) => {
      const label = n === 0 ? "Nur Tagestrip" : n === 1 ? "Max. 1 Nacht" : `Max. ${n} Nächte`;
      return `<option value="${n}" ${state.maxNights === n ? "selected" : ""}>${label}</option>`;
    })
    .join("");

  const sessionHourOptions = [1, 2, 3, 4]
    .map((h) => {
      const label = `Min. ${h} Std. Wind`;
      return `<option value="${h}" ${state.minSessionHours === h ? "selected" : ""}>${label}</option>`;
    })
    .join("");

  const rankedSpots = rec.top_spots || [];
  const colsClass =
    rankedSpots.length === 1
      ? "is-cols-1"
      : rankedSpots.length === 2
        ? "is-cols-2"
        : "is-cols-3";

  const compareMarkup =
    rankedSpots.length > 0
      ? `
        <div class="coast-compare-grid ${colsClass}">
          ${rankedSpots.map((ev, idx) => renderRankedSpotBox(ev, idx + 1)).join("")}
        </div>
      `
      : "";

  tripAdvisorEl.innerHTML = `
    <div class="trip-advisor-top">
      <div class="trip-controls">
        <div class="trip-day-pills" aria-label="Wunschtag wählen">
          ${dayPills}
        </div>
        <select id="trip-hours-select" class="trip-nights-select" aria-label="Mindestdauer Wind am Stück">
          ${sessionHourOptions}
        </select>
        <select id="trip-nights-select" class="trip-nights-select" aria-label="Maximale Nächte">
          ${nightsOptions}
        </select>
      </div>
    </div>
    <h2 class="trip-headline">${escapeHtml(rec.headline)}</h2>
    <p class="trip-reason">${escapeHtml(rec.reason)}</p>
    ${compareMarkup}
    ${renderTrafficStrip(rec.traffic_by_region)}
  `;
}

async function fetchLiveRecommendation() {
  const params = new URLSearchParams();
  if (state.region) params.set("region", state.region);
  if (state.startDate) params.set("start_date", state.startDate);
  params.set("max_nights", String(state.maxNights));
  params.set("min_session_hours", String(state.minSessionHours));
  params.set("daylight_only", "true");

  try {
    const res = await fetch(`/recommendations/live?${params.toString()}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.liveRec = await res.json();
    renderTripAdvisor();
    if (state.board) {
      renderBoard();
    }
  } catch (err) {
    if (tripAdvisorEl) {
      tripAdvisorEl.innerHTML = `<div class="muted-text">Fehler bei Live-Empfehlung: ${escapeHtml(err.message)}</div>`;
    }
  }
}

let syncBannerTimer = null;

function hideSyncBanner() {
  if (syncBannerTimer) {
    window.clearTimeout(syncBannerTimer);
    syncBannerTimer = null;
  }
  if (syncBannerEl) {
    syncBannerEl.hidden = true;
  }
}

function showSyncBanner(message, variant = "") {
  if (!syncBannerEl) return;
  if (syncBannerTimer) {
    window.clearTimeout(syncBannerTimer);
    syncBannerTimer = null;
  }
  syncBannerEl.textContent = message;
  syncBannerEl.className = `sync-banner${variant ? ` is-${variant}` : ""}`;
  syncBannerEl.title = "Zum Schließen klicken";
  syncBannerEl.hidden = false;

  if (variant === "success") {
    syncBannerTimer = window.setTimeout(() => {
      hideSyncBanner();
    }, 4000);
  }
}

syncBannerEl?.addEventListener("click", hideSyncBanner);

async function syncAllSpots() {
  if (syncAllBtn) {
    syncAllBtn.disabled = true;
    syncAllBtn.textContent = "Synchronisiere...";
  }
  showSyncBanner("Rufe DWD Live-Wind (Bright Sky) und Prognosen (Open-Meteo) ab...");

  const params = new URLSearchParams();
  if (state.region) {
    params.set("region", state.region);
  }
  const query = params.toString() ? `?${params.toString()}` : "";

  try {
    const res = await fetch(`/spots/sync-all${query}`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    const count = (data.results || []).length;
    const totalLive = (data.results || []).reduce(
      (acc, r) => acc + (r.live_readings_saved || 0),
      0
    );
    showSyncBanner(
      `${count} Spots synchronisiert (${totalLive} DWD Live-Messpunkte aktualisiert).`,
      "success"
    );
    state.cardUi.clear();
    await Promise.all([fetchBoard(), fetchLiveRecommendation()]);
  } catch (err) {
    showSyncBanner(`Live-Abruf fehlgeschlagen: ${err.message}`, "error");
  } finally {
    if (syncAllBtn) {
      syncAllBtn.disabled = false;
      syncAllBtn.textContent =
        state.layout.controlTexts["sync-live"] || DEFAULT_CONTROL_TEXTS["sync-live"];
    }
  }
}

async function syncSingleSpot(spotId, spotName) {
  showSyncBanner(`Synchronisiere Live-Daten für ${spotName}...`);
  try {
    const res = await fetch(`/spots/${spotId}/sync-weather`, { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    const stationInfo = data.station_name ? ` (Station: ${data.station_name})` : "";
    showSyncBanner(
      `${data.spot_name}: ${data.forecasts_saved} Prognose-Slots und ${data.live_readings_saved} Live-Messpunkte geladen${stationInfo}.`,
      "success"
    );
    state.cardUi.delete(spotId);
    await Promise.all([fetchBoard(), fetchLiveRecommendation()]);
  } catch (err) {
    showSyncBanner(`Sync für ${spotName} fehlgeschlagen: ${err.message}`, "error");
  }
}

function resolveLiveVisible(spotId, ui) {
  if (ui && typeof ui.liveVisible === "boolean") {
    return ui.liveVisible;
  }
  const recommendedSpotId = state.liveRec?.best_spot?.spot_id ?? null;
  return recommendedSpotId !== null && Number(recommendedSpotId) === Number(spotId);
}

function getCardState(spotId, item) {
  if (!state.cardUi.has(spotId)) {
    const saved = state.layout.spotPrefs[String(spotId)] || {};
    state.cardUi.set(spotId, {
      activeDate: item.active_date,
      hourlyOpen: false,
      trafficOpen: false,
      infoOpen: false,
      overnightLoading: false,
      spotVisible: saved.spotVisible ?? true,
      matrixVisible: saved.matrixVisible ?? true,
      showSwell: saved.showSwell ?? item.swell_available,
      liveVisible: typeof saved.liveVisible === "boolean" ? saved.liveVisible : null,
      menuOpen: false,
    });
  }
  return state.cardUi.get(spotId);
}

function syncSpotPrefToLayout(spotId, ui) {
  const pref = {
    spotVisible: ui.spotVisible,
    matrixVisible: ui.matrixVisible,
    showSwell: ui.showSwell,
  };
  if (typeof ui.liveVisible === "boolean") {
    pref.liveVisible = ui.liveVisible;
  }
  state.layout.spotPrefs[String(spotId)] = pref;
}

function getOrderedSpots() {
  const spots = state.board?.spots || [];
  if (!spots.length) return [];

  const sortMode = state.layout.spotSort || "manual";

  if (sortMode === "drive") {
    return [...spots].sort(
      (a, b) =>
        (a.spot.drive_minutes_from_hh || 999) -
          (b.spot.drive_minutes_from_hh || 999) ||
        a.spot.name.localeCompare(b.spot.name, "de")
    );
  }

  if (sortMode === "alpha") {
    return [...spots].sort((a, b) =>
      a.spot.name.localeCompare(b.spot.name, "de")
    );
  }

  if (sortMode === "region") {
    return [...spots].sort(
      (a, b) =>
        a.spot.region.localeCompare(b.spot.region, "de") ||
        (a.spot.drive_minutes_from_hh || 999) -
          (b.spot.drive_minutes_from_hh || 999)
    );
  }

  if (sortMode === "recommended") {
    const topRank = new Map(
      (state.liveRec?.top_spots || []).map((ev, idx) => [ev.spot_id, idx])
    );
    const goodDays = (item) =>
      (item.daily_matrix || []).filter((d) => d.wingfoil_status === "good").length;
    const peakWind = (item) =>
      Math.max(0, ...(item.daily_matrix || []).map((d) => d.wind_knots || 0));

    return [...spots].sort((a, b) => {
      const aActive = a.spot.alert_status === "active" ? 0 : 1;
      const bActive = b.spot.alert_status === "active" ? 0 : 1;
      if (aActive !== bActive) return aActive - bActive;

      const rA = topRank.has(a.spot.id) ? topRank.get(a.spot.id) : 999;
      const rB = topRank.has(b.spot.id) ? topRank.get(b.spot.id) : 999;
      if (rA !== rB) return rA - rB;

      const gDiff = goodDays(b) - goodDays(a);
      if (gDiff !== 0) return gDiff;

      const wDiff = peakWind(b) - peakWind(a);
      if (wDiff !== 0) return wDiff;

      return (a.spot.drive_minutes_from_hh || 999) - (b.spot.drive_minutes_from_hh || 999);
    });
  }

  // Default: manual order saved in localStorage
  const orderIndex = new Map(
    state.layout.spotOrder.map((id, idx) => [Number(id), idx])
  );
  return [...spots].sort((a, b) => {
    const idxA = orderIndex.has(a.spot.id) ? orderIndex.get(a.spot.id) : 9999;
    const idxB = orderIndex.has(b.spot.id) ? orderIndex.get(b.spot.id) : 9999;
    if (idxA !== idxB) return idxA - idxB;
    return a.spot.id - b.spot.id;
  });
}

function applyControlLayout() {
  if (!topbarControlsEl) return;

  // Apply saved button order
  state.layout.controlOrder.forEach((ctrlId) => {
    const el = topbarControlsEl.querySelector(
      `.editable-control[data-control-id="${ctrlId}"]`
    );
    if (el) {
      topbarControlsEl.appendChild(el);
    }
  });

  // Apply sizes, visibility, draggable state, and editable labels
  topbarControlsEl.querySelectorAll(".editable-control").forEach((el) => {
    const ctrlId = el.dataset.controlId;
    const isVisible = state.layout.controlVisible[ctrlId] !== false;
    el.draggable = state.layoutEditMode;
    el.classList.toggle("is-module-hidden", !isVisible);

    const visToggle = el.querySelector("[data-toggle-control-vis]");
    if (visToggle) {
      visToggle.textContent = isVisible ? "An" : "Aus";
      visToggle.classList.toggle("is-off", !isVisible);
    }

    const savedSize = state.layout.controlSizes[ctrlId];
    if (savedSize && savedSize.width) {
      el.style.width = `${savedSize.width}px`;
    } else {
      el.style.width = "";
    }
    if (savedSize && savedSize.height) {
      el.style.height = `${savedSize.height}px`;
    } else {
      el.style.height = "";
    }
  });

  topbarControlsEl.querySelectorAll("[data-text-id]").forEach((btn) => {
    const textId = btn.dataset.textId;
    const savedText = state.layout.controlTexts[textId];
    if (savedText !== undefined && btn.textContent.trim() !== savedText) {
      btn.textContent = savedText;
    }
    btn.contentEditable = state.layoutEditMode ? "true" : "false";
    btn.spellcheck = false;
  });
}

function captureEditedControlTexts() {
  if (!topbarControlsEl) return;
  topbarControlsEl.querySelectorAll("[data-text-id]").forEach((btn) => {
    const textId = btn.dataset.textId;
    const cleaned = btn.textContent.replace(/\s+/g, " ").trim();
    if (cleaned) {
      state.layout.controlTexts[textId] = cleaned;
      btn.textContent = cleaned;
    }
  });
}

function applyTheme() {
  const activeTheme = AVAILABLE_THEMES.includes(state.layout.theme)
    ? state.layout.theme
    : "travel-buddy";
  AVAILABLE_THEMES.forEach((name) => {
    document.body.classList.toggle(`theme-${name}`, activeTheme === name);
  });
  if (themeSelectEl) {
    themeSelectEl.value = activeTheme;
  }
}

function syncSwitchControls() {
  const recBtn = document.getElementById("toggle-recommendations-btn");
  if (recBtn) {
    const isRecOn = Boolean(state.layout.moduleVisible.recommendations);
    recBtn.classList.toggle("is-on", isRecOn);
    recBtn.setAttribute("aria-checked", isRecOn ? "true" : "false");
  }
  const trafficBtn = document.getElementById("toggle-traffic-btn");
  if (trafficBtn) {
    const isTrafficOn = Boolean(state.layout.trafficVisible);
    trafficBtn.classList.toggle("is-on", isTrafficOn);
    trafficBtn.setAttribute("aria-checked", isTrafficOn ? "true" : "false");
  }
}

function applyPageLayout() {
  applyTheme();
  document.body.classList.toggle("is-layout-editing", state.layoutEditMode);
  if (layoutToolbarEl) {
    layoutToolbarEl.hidden = !state.layoutEditMode;
  }
  if (layoutToggleBtn) {
    layoutToggleBtn.classList.toggle("is-active", state.layoutEditMode);
    layoutToggleBtn.setAttribute(
      "aria-pressed",
      state.layoutEditMode ? "true" : "false"
    );
    layoutToggleBtn.textContent = state.layoutEditMode
      ? "Layout speichern"
      : "Layout bearbeiten";
  }

  applyControlLayout();
  syncSwitchControls();

  if (spotSortSelectEl) {
    spotSortSelectEl.value = state.layout.spotSort || "manual";
  }

  if (!layoutRootEl) return;

  // Apply saved module order
  state.layout.moduleOrder.forEach((modId) => {
    const el = layoutRootEl.querySelector(`.layout-module[data-module-id="${modId}"]`);
    if (el) {
      layoutRootEl.appendChild(el);
    }
  });

  // Apply draggable state and visibility flags
  layoutRootEl.querySelectorAll(".layout-module").forEach((el) => {
    const modId = el.dataset.moduleId;
    const visible = state.layout.moduleVisible[modId] !== false;
    el.draggable = state.layoutEditMode;
    el.classList.toggle("is-module-hidden", !visible);

    const visBtn = el.querySelector('[data-layout-action="toggle-visible"]');
    if (visBtn) {
      visBtn.textContent = visible ? "Sichtbar" : "Ausgeblendet";
      visBtn.classList.toggle("is-off", !visible);
    }

    if (modId === "recommendations" && recPanelEl) {
      recPanelEl.hidden = !visible && !state.layoutEditMode;
      if (visible && !recListEl.innerHTML.trim()) {
        loadRecommendations();
      }
    }
  });
}

function moveModuleInOrder(moduleId, delta) {
  const order = state.layout.moduleOrder;
  const idx = order.indexOf(moduleId);
  if (idx === -1) return;
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= order.length) return;
  [order[idx], order[nextIdx]] = [order[nextIdx], order[idx]];
  applyPageLayout();
}

function moveSpotInOrder(spotId, delta) {
  const orderedIds = getOrderedSpots().map((item) => item.spot.id);
  const idx = orderedIds.indexOf(spotId);
  if (idx === -1) return;
  const nextIdx = idx + delta;
  if (nextIdx < 0 || nextIdx >= orderedIds.length) return;
  [orderedIds[idx], orderedIds[nextIdx]] = [orderedIds[nextIdx], orderedIds[idx]];
  state.layout.spotOrder = orderedIds;
  state.layout.spotSort = "manual";
  if (spotSortSelectEl) spotSortSelectEl.value = "manual";
  renderBoard();
}

function renderBoard() {
  const orderedSpots = getOrderedSpots();
  if (spotCountLabelEl) {
    const activeCount = orderedSpots.filter(
      (item) => item.spot.alert_status === "active"
    ).length;
    spotCountLabelEl.textContent =
      orderedSpots.length === activeCount
        ? `${orderedSpots.length} Spots`
        : `${orderedSpots.length} Spots (${activeCount} aktiv)`;
  }
  if (!state.board || orderedSpots.length === 0) {
    boardEl.innerHTML = `
      <div class="empty-state">
        <img src="/assets/brand/logo-mark.png?v=20261221a" alt="" class="empty-state-logo" aria-hidden="true" />
        <div>Keine Spots für diese Auswahl vorhanden.</div>
      </div>
    `;
    return;
  }

  boardEl.innerHTML = orderedSpots
    .map((item) => {
      const ui = getCardState(item.spot.id, item);
      const effectiveUi = { ...ui, liveVisible: resolveLiveVisible(item.spot.id, ui) };
      const trafficInfo = state.liveRec?.traffic_by_region?.[item.spot.region] || null;
      return renderSpotCard(item, effectiveUi, state.layoutEditMode, trafficInfo);
    })
    .join("");

  if (timestampEl && state.board.generated_at) {
    timestampEl.textContent = `Stand: ${state.board.generated_at}`;
  }
}

async function fetchBoard() {
  const params = new URLSearchParams();
  if (state.region) {
    params.set("region", state.region);
  }
  if (state.startDate) {
    params.set("active_date", state.startDate);
  }
  params.set("min_session_hours", String(state.minSessionHours));
  params.set("daylight_only", "true");
  const query = params.toString() ? `?${params.toString()}` : "";
  try {
    const res = await fetch(`/spots/board${query}`);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    state.board = await res.json();
    renderBoard();
  } catch (err) {
    boardEl.innerHTML = `
      <div class="empty-state">
        Fehler beim Laden der Spot-Daten: ${escapeHtml(err.message)}
      </div>
    `;
  }
}

async function cycleAlertStatus(spotId) {
  const item = state.board?.spots?.find((s) => s.spot.id === spotId);
  if (!item) return;

  const updatedStatus = nextAlertStatus(item.spot.alert_status);
  try {
    const res = await fetch(`/spots/${spotId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alert_status: updatedStatus }),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const updatedSpot = await res.json();
    item.spot.alert_status = updatedSpot.alert_status;
    item.alert_status = updatedSpot.alert_status;
    renderBoard();
    await fetchLiveRecommendation();
    const label = updatedSpot.alert_status === "active" ? "wieder aktiv" : "für Empfehlungen pausiert";
    showSyncBanner(`${item.spot.name} ist jetzt ${label}.`, "success");
  } catch (err) {
    console.error("Alert-Status konnte nicht aktualisiert werden:", err);
  }
}

function formatApiErrorDetail(detail, status) {
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const loc = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
        return loc ? `${loc}: ${item.msg}` : item.msg || JSON.stringify(item);
      })
      .join(" | ");
  }
  if (typeof detail === "string" && detail.trim()) {
    return detail.trim();
  }
  if (status === 400) return "Ungültige Anfrage (z. B. unbekannte prompt_version).";
  if (status === 422) return "Validierungsfehler in den Eingabeparametern.";
  if (status === 502) return "Upstream-Provider-Fehler oder Token-Limit erreicht.";
  return `HTTP ${status}`;
}

function showWorkbenchError(status, detail) {
  if (!workbenchErrorEl) return;
  const label =
    status === 400
      ? "HTTP 400 · Ungültige Anfrage"
      : status === 422
        ? "HTTP 422 · Validierungsfehler"
        : status === 502
          ? "HTTP 502 · Provider-/Modellfehler"
          : `HTTP ${status}`;
  workbenchErrorEl.innerHTML = `<span class="workbench-error-code">${escapeHtml(label)}</span>${escapeHtml(formatApiErrorDetail(detail, status))}`;
  workbenchErrorEl.hidden = false;
}

function hideWorkbenchError() {
  if (workbenchErrorEl) {
    workbenchErrorEl.hidden = true;
    workbenchErrorEl.textContent = "";
  }
}

function renderWorkbenchRecommendation(rec) {
  if (!workbenchResultEl || !rec) return;
  const stayText = rec.stay_overnight
    ? `Ja, ${rec.nights} ${rec.nights === 1 ? "Nacht" : "Nächte"}`
    : "Nein (Tagestrip / 0 Nächte)";
  const regionText =
    rec.recommended_region === "ostsee"
      ? "Ostsee"
      : rec.recommended_region === "nordsee"
        ? "Nordsee"
        : "Keine";
  const latencyStr =
    rec.latency_s !== null && rec.latency_s !== undefined
      ? `${rec.latency_s} s`
      : "nicht geloggt";
  const tokensStr =
    rec.total_tokens !== null && rec.total_tokens !== undefined
      ? `${rec.total_tokens} tok`
      : "nicht geloggt";

  workbenchResultEl.innerHTML = `
    <div class="workbench-result-grid">
      <div class="workbench-kpi">
        <div class="workbench-kpi-label">Region</div>
        <div class="workbench-kpi-value">${escapeHtml(regionText)}</div>
      </div>
      <div class="workbench-kpi">
        <div class="workbench-kpi-label">Übernachtung</div>
        <div class="workbench-kpi-value">${escapeHtml(stayText)}</div>
      </div>
      <div class="workbench-kpi">
        <div class="workbench-kpi-label">Modell / Prompt</div>
        <div class="workbench-kpi-value">${escapeHtml(rec.prompt_version)} · ${escapeHtml(latencyStr)}</div>
      </div>
    </div>
    <div class="workbench-section-label">Zusammenfassung (ID ${rec.id} · ${escapeHtml(tokensStr)})</div>
    <p class="rec-summary">${escapeHtml(rec.summary)}</p>
    <div class="workbench-alt-box">
      <strong>Alternativprogramm:</strong> ${escapeHtml(rec.alternative_program)}
    </div>
  `;
}

async function loadRecommendations() {
  recListEl.innerHTML = `<div class="muted-text">Lade Empfehlungen...</div>`;
  try {
    const res = await fetch("/recommendations");
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const recs = await res.json();
    if (!recs.length) {
      recListEl.innerHTML = `<div class="muted-text">Noch keine KI-Empfehlungen gespeichert.</div>`;
      return;
    }

    renderWorkbenchRecommendation(recs[0]);

    recListEl.innerHTML = recs
      .slice(0, 6)
      .map((rec) => {
        const latencyLabel =
          rec.latency_s !== null && rec.latency_s !== undefined
            ? `${rec.latency_s} s`
            : "nicht geloggt";
        const tokensLabel =
          rec.total_tokens !== null && rec.total_tokens !== undefined
            ? `${rec.total_tokens} tok (${rec.input_tokens ?? "-"} / ${rec.output_tokens ?? "-"})`
            : "nicht geloggt";
        return `
          <div class="rec-item">
            <div class="rec-meta">
              <span><strong>ID ${rec.id}</strong></span>
              <span>Region: ${escapeHtml(rec.recommended_region)}</span>
              <span>Nächte: ${rec.nights}</span>
              <span>Modell: ${escapeHtml(rec.model_name)}</span>
              <span>Prompt: ${escapeHtml(rec.prompt_version)}</span>
              <span>Latenz: ${escapeHtml(latencyLabel)}</span>
              <span>Tokens: ${escapeHtml(tokensLabel)}</span>
            </div>
            <p class="rec-summary">${escapeHtml(rec.summary)}</p>
            <p class="rec-alt">Alternative: ${escapeHtml(rec.alternative_program)}</p>
          </div>
        `;
      })
      .join("");
  } catch (err) {
    recListEl.innerHTML = `<div class="muted-text">Fehler beim Laden: ${escapeHtml(err.message)}</div>`;
  }
}

async function fetchOvernightTipForSpot(spotId) {
  const item = state.board?.spots?.find((s) => s.spot.id === spotId);
  if (!item) return;
  const ui = getCardState(spotId, item);
  ui.overnightLoading = true;
  ui.infoOpen = true;
  renderBoard();

  try {
    const res = await fetch(`/spots/${spotId}/overnight-tip`, { method: "POST" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(formatApiErrorDetail(data.detail, res.status));
    }
    if (data.spot) {
      item.spot = data.spot;
    }
    const sourceLabel =
      data.source === "openstreetmap"
        ? "OpenStreetMap"
        : data.source === "ai+geocoding"
          ? "KI + Geocoding"
          : "KI-Tipp";
    showSyncBanner(
      `Übernachtungsempfehlung gespeichert: ${item.spot.overnight_spot_name || "Aktualisiert"} (${sourceLabel}).`,
      "success"
    );
  } catch (err) {
    showSyncBanner(
      `Übernachtungsempfehlung fehlgeschlagen: ${err.message}`,
      "error"
    );
  } finally {
    ui.overnightLoading = false;
    renderBoard();
  }
}

boardEl.addEventListener("click", (event) => {
  const trigger = event.target.closest("[data-action]");
  if (!trigger) {
    let changed = false;
    state.cardUi.forEach((ui) => {
      if (ui.menuOpen) {
        ui.menuOpen = false;
        changed = true;
      }
    });
    if (changed) renderBoard();
    return;
  }

  const action = trigger.dataset.action;
  const spotId = Number(trigger.dataset.spotId);
  const item = state.board?.spots?.find((s) => s.spot.id === spotId);
  if (!item) return;

  const ui = getCardState(spotId, item);

  if (action === "select-day") {
    const date = trigger.dataset.date;
    if (ui.activeDate === date) {
      ui.hourlyOpen = !ui.hourlyOpen;
    } else {
      ui.activeDate = date;
      ui.hourlyOpen = true;
    }
    ui.menuOpen = false;
    renderBoard();
    return;
  }

  if (action === "toggle-hourly") {
    ui.hourlyOpen = !ui.hourlyOpen;
    ui.menuOpen = false;
    renderBoard();
    return;
  }

  if (action === "toggle-spot-traffic") {
    ui.trafficOpen = !ui.trafficOpen;
    ui.menuOpen = false;
    renderBoard();
    return;
  }

  if (action === "toggle-spot-info") {
    ui.infoOpen = !ui.infoOpen;
    ui.menuOpen = false;
    renderBoard();
    return;
  }

  if (action === "fetch-overnight-tip") {
    ui.menuOpen = false;
    fetchOvernightTipForSpot(spotId);
    return;
  }

  if (action === "copy-overnight-name") {
    const text = item.spot.overnight_spot_name || "";
    if (text) {
      navigator.clipboard?.writeText(text).catch(() => {});
      const prev = trigger.textContent;
      trigger.textContent = "Kopiert";
      window.setTimeout(() => {
        trigger.textContent = prev;
      }, 1500);
      showSyncBanner(`"${text}" für die Stellplatz-App kopiert.`, "success");
    }
    return;
  }

  if (action === "toggle-swell") {
    ui.showSwell = !ui.showSwell;
    ui.menuOpen = false;
    syncSpotPrefToLayout(spotId, ui);
    renderBoard();
    return;
  }

  if (action === "toggle-live") {
    const currentlyVisible = resolveLiveVisible(spotId, ui);
    ui.liveVisible = !currentlyVisible;
    ui.menuOpen = false;
    if (state.layoutEditMode) {
      syncSpotPrefToLayout(spotId, ui);
    }
    renderBoard();
    return;
  }

  if (action === "toggle-matrix") {
    ui.matrixVisible = !ui.matrixVisible;
    syncSpotPrefToLayout(spotId, ui);
    renderBoard();
    return;
  }

  if (action === "toggle-spot-visible") {
    ui.spotVisible = !ui.spotVisible;
    syncSpotPrefToLayout(spotId, ui);
    renderBoard();
    return;
  }

  if (action === "move-spot-up") {
    moveSpotInOrder(spotId, -1);
    return;
  }

  if (action === "move-spot-down") {
    moveSpotInOrder(spotId, 1);
    return;
  }

  if (action === "toggle-menu") {
    const nextOpen = !ui.menuOpen;
    state.cardUi.forEach((entry) => {
      entry.menuOpen = false;
    });
    ui.menuOpen = nextOpen;
    renderBoard();
    return;
  }

  if (action === "cycle-alert") {
    cycleAlertStatus(spotId);
    return;
  }

  if (action === "sync-spot") {
    ui.menuOpen = false;
    renderBoard();
    syncSingleSpot(spotId, item.spot.name);
    return;
  }

  if (action === "edit-spot") {
    ui.menuOpen = false;
    renderBoard();
    openSpotModal(item.spot);
    return;
  }

  if (action === "delete-spot") {
    ui.menuOpen = false;
    renderBoard();
    deleteSpotById(spotId, item.spot.name);
  }
});

document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (state.layoutEditMode) return;
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("is-active"));
    btn.classList.add("is-active");
    state.region = btn.dataset.region || "";
    fetchBoard();
    fetchLiveRecommendation();
  });
});

function jumpToSpotForecast(spotId, targetDate) {
  const item = state.board?.spots?.find((s) => s.spot.id === spotId);
  if (item) {
    const ui = getCardState(spotId, item);
    if (targetDate) {
      ui.activeDate = targetDate;
    }
    ui.hourlyOpen = true;
    ui.spotVisible = true;
    renderBoard();
  }

  const cardEl = boardEl?.querySelector(`.spot-card[data-spot-id="${spotId}"]`);
  if (!cardEl) return;

  cardEl.scrollIntoView({ behavior: "smooth", block: "start" });
  cardEl.classList.remove("is-jump-highlight");
  void cardEl.offsetWidth;
  cardEl.classList.add("is-jump-highlight");
  window.setTimeout(() => {
    cardEl.classList.remove("is-jump-highlight");
  }, 1500);
}

tripAdvisorEl?.addEventListener("click", (event) => {
  const jumpBox = event.target.closest("[data-jump-spot-id]");
  if (jumpBox) {
    const spotId = Number(jumpBox.dataset.jumpSpotId);
    const targetDate = jumpBox.dataset.jumpDate || "";
    if (spotId) {
      jumpToSpotForecast(spotId, targetDate);
    }
    return;
  }

  const trafficBtn = event.target.closest("[data-traffic-region]");
  if (trafficBtn) {
    const reg = trafficBtn.dataset.trafficRegion || "";
    state.openTrafficRegion = state.openTrafficRegion === reg ? "" : reg;
    renderTripAdvisor();
    return;
  }

  const pill = event.target.closest("[data-trip-date]");
  if (!pill) return;
  state.startDate = pill.dataset.tripDate || "";
  state.cardUi.forEach((ui) => {
    if (state.startDate) ui.activeDate = state.startDate;
  });
  fetchLiveRecommendation();
  fetchBoard();
});

tripAdvisorEl?.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const jumpBox = event.target.closest("[data-jump-spot-id]");
  if (!jumpBox) return;
  event.preventDefault();
  const spotId = Number(jumpBox.dataset.jumpSpotId);
  const targetDate = jumpBox.dataset.jumpDate || "";
  if (spotId) {
    jumpToSpotForecast(spotId, targetDate);
  }
});

tripAdvisorEl?.addEventListener("change", (event) => {
  if (event.target && event.target.id === "trip-nights-select") {
    state.maxNights = Number(event.target.value);
    fetchLiveRecommendation();
  }
  if (event.target && event.target.id === "trip-hours-select") {
    state.minSessionHours = Number(event.target.value);
    fetchLiveRecommendation();
    fetchBoard();
  }
});

workbenchFormEl?.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideWorkbenchError();
  const btn = document.getElementById("create-ai-rec-btn");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Generiere...";
  }

  const regionVal = wbRegionEl?.value || "";
  const maxNightsVal = wbMaxNightsEl?.value !== "" ? Number(wbMaxNightsEl.value) : 2;
  const promptVersionVal = (wbPromptVersionEl?.value || "w5-v2").trim();
  const tempVal = wbTemperatureEl?.value !== "" ? Number(wbTemperatureEl.value) : 0.2;

  try {
    const res = await fetch("/recommendations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        region: regionVal || null,
        max_nights: maxNightsVal,
        prompt_version: promptVersionVal,
        temperature: tempVal,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      showWorkbenchError(res.status, data.detail);
      showSyncBanner(
        `Empfehlung fehlgeschlagen (HTTP ${res.status}): ${formatApiErrorDetail(data.detail, res.status)}`,
        "error"
      );
      return;
    }
    renderWorkbenchRecommendation(data);
    showSyncBanner(`Neue KI-Empfehlung (ID ${data.id}) erstellt.`, "success");
    await loadRecommendations();
  } catch (err) {
    showWorkbenchError(502, err.message);
    showSyncBanner(`KI-Empfehlung fehlgeschlagen: ${err.message}`, "error");
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "Empfehlung generieren";
    }
  }
});

document.getElementById("add-spot-btn")?.addEventListener("click", () => {
  if (state.layoutEditMode) return;
  openSpotModal(null);
});

document.getElementById("close-spot-modal-btn")?.addEventListener("click", closeSpotModal);
document.getElementById("cancel-spot-modal-btn")?.addEventListener("click", closeSpotModal);
document.getElementById("lookup-spot-btn")?.addEventListener("click", lookupSpotDriveTime);

toggleSpotAiBtn?.addEventListener("click", toggleSpotAiPanel);
aiSpotRegionEl?.addEventListener("change", () => {
  if (state.spotAi.open) {
    fetchSpotCoverage();
  }
});
runSpotSuggestBtn?.addEventListener("click", () => {
  requestSpotSuggestions();
});
spotAiResultsEl?.addEventListener("click", (event) => {
  const copyBtn = event.target.closest("[data-copy-text]");
  if (copyBtn) {
    const text = copyBtn.dataset.copyText || "";
    if (text) {
      navigator.clipboard?.writeText(text).catch(() => {});
      const prev = copyBtn.textContent;
      copyBtn.textContent = "Kopiert";
      copyBtn.classList.add("is-copied");
      window.setTimeout(() => {
        copyBtn.textContent = prev;
        copyBtn.classList.remove("is-copied");
      }, 1500);
    }
    return;
  }
  const applyBtn = event.target.closest("[data-apply-suggestion]");
  if (!applyBtn) return;
  const idx = Number(applyBtn.dataset.applySuggestion);
  if (!Number.isNaN(idx)) {
    applySpotSuggestion(idx);
  }
});

deleteSpotModalBtn?.addEventListener("click", () => {
  const spotId = Number(fieldId.value);
  if (spotId) {
    deleteSpotById(spotId, fieldName.value.trim() || `ID ${spotId}`);
  }
});

spotModalEl?.addEventListener("click", (event) => {
  if (event.target === spotModalEl) {
    closeSpotModal();
  }
});

spotFormEl?.addEventListener("submit", async (event) => {
  event.preventDefault();
  spotFormErrorEl.hidden = true;
  const saveBtn = document.getElementById("save-spot-btn");
  if (saveBtn) {
    saveBtn.disabled = true;
    saveBtn.textContent = "Speichere...";
  }

  const editingId = fieldId.value ? Number(fieldId.value) : null;
  const driveRaw = fieldDrive.value.trim();
  const latRaw = fieldLat.value.trim();
  const lonRaw = fieldLon.value.trim();

  const payload = {
    name: fieldName.value.trim(),
    region: fieldRegion.value,
    best_wind_dirs: fieldDirs.value.trim(),
    min_knots: Number(fieldKnots.value),
    bus_overnight_ok: fieldBus.checked,
    latitude: latRaw ? Number(latRaw) : null,
    longitude: lonRaw ? Number(lonRaw) : null,
    overnight_spot_name: (fieldOvernightName?.value || "").trim() || null,
    overnight_spot_info: (fieldOvernightInfo?.value || "").trim() || null,
  };
  if (driveRaw) {
    payload.drive_minutes_from_hh = Number(driveRaw);
  }

  try {
    const url = editingId ? `/spots/${editingId}` : "/spots";
    const method = editingId ? "PUT" : "POST";
    const res = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const saved = await res.json();
    if (!res.ok) {
      throw new Error(saved.detail || `HTTP ${res.status}`);
    }
    closeSpotModal();
    if (editingId) {
      showSyncBanner(`Spot "${saved.name}" gespeichert.`, "success");
      await Promise.all([fetchBoard(), fetchLiveRecommendation()]);
    } else {
      showSyncBanner(
        `Spot "${saved.name}" angelegt (${formatDurationHHMM(saved.drive_minutes_from_hh)} h ab HH) - lade Wetterdaten...`,
        "success"
      );
      await syncSingleSpot(saved.id, saved.name);
    }
  } catch (err) {
    spotFormErrorEl.textContent = err.message;
    spotFormErrorEl.hidden = false;
  } finally {
    if (saveBtn) {
      saveBtn.disabled = false;
      saveBtn.textContent = "Speichern";
    }
  }
});

document.getElementById("sync-live-btn")?.addEventListener("click", () => {
  if (state.layoutEditMode) return;
  syncAllSpots();
});

spotSortSelectEl?.addEventListener("change", () => {
  state.layout.spotSort = spotSortSelectEl.value || "manual";
  saveLayoutConfig(state.layout);
  renderBoard();
});

document.getElementById("toggle-traffic-btn")?.addEventListener("click", () => {
  if (state.layoutEditMode) return;
  state.layout.trafficVisible = !state.layout.trafficVisible;
  saveLayoutConfig(state.layout);
  syncSwitchControls();
  renderTripAdvisor();
});

document.getElementById("toggle-recommendations-btn")?.addEventListener("click", () => {
  if (state.layoutEditMode) return;
  const nextVisible = !state.layout.moduleVisible.recommendations;
  state.layout.moduleVisible.recommendations = nextVisible;
  if (nextVisible) {
    const order = state.layout.moduleOrder;
    const recIdx = order.indexOf("recommendations");
    const tripIdx = order.indexOf("trip-advisor");
    if (recIdx !== -1 && tripIdx !== -1 && recIdx < tripIdx) {
      order.splice(recIdx, 1);
      const newTripIdx = order.indexOf("trip-advisor");
      order.splice(newTripIdx + 1, 0, "recommendations");
      saveLayoutConfig(state.layout);
    }
  }
  applyPageLayout();
  if (nextVisible) {
    loadRecommendations();
  }
});

document.getElementById("close-recommendations-btn")?.addEventListener("click", () => {
  state.layout.moduleVisible.recommendations = false;
  applyPageLayout();
});

themeSelectEl?.addEventListener("change", () => {
  const nextTheme = themeSelectEl.value;
  if (!AVAILABLE_THEMES.includes(nextTheme)) return;
  state.layout.theme = nextTheme;
  saveLayoutConfig(state.layout);
  applyTheme();
  showSyncBanner(
    `Design gewechselt: ${THEME_LABELS[nextTheme] || nextTheme}.`,
    "success"
  );
});

layoutToggleBtn?.addEventListener("click", () => {
  if (state.layoutEditMode) {
    captureEditedControlTexts();
    state.layoutEditMode = false;
    saveLayoutConfig(state.layout);
    applyPageLayout();
    renderBoard();
    showSyncBanner("Layout-Positionen, Button-Größen und Texte gespeichert.", "success");
  } else {
    state.layoutEditMode = true;
    applyPageLayout();
    renderBoard();
  }
});

topbarControlsEl?.addEventListener("click", (event) => {
  if (!state.layoutEditMode) return;
  const visBtn = event.target.closest("[data-toggle-control-vis]");
  if (!visBtn) return;
  event.preventDefault();
  event.stopPropagation();
  const ctrlId = visBtn.dataset.toggleControlVis;
  state.layout.controlVisible[ctrlId] =
    state.layout.controlVisible[ctrlId] === false;
  applyControlLayout();
});

// Inline text editing in topbar buttons during layout mode
topbarControlsEl?.addEventListener("keydown", (event) => {
  if (!state.layoutEditMode) return;
  const target = event.target.closest("[data-text-id]");
  if (!target) return;
  if (event.key === "Enter") {
    event.preventDefault();
    target.blur();
  }
});

topbarControlsEl?.addEventListener("focusout", (event) => {
  if (!state.layoutEditMode) return;
  const target = event.target.closest("[data-text-id]");
  if (!target) return;
  const textId = target.dataset.textId;
  const cleaned = target.textContent.replace(/\s+/g, " ").trim();
  if (cleaned) {
    state.layout.controlTexts[textId] = cleaned;
    target.textContent = cleaned;
  } else {
    target.textContent =
      state.layout.controlTexts[textId] || DEFAULT_CONTROL_TEXTS[textId] || "";
  }
});

// Drag & Drop reordering for topbar buttons/controls
let draggedControlId = null;
let activeResize = null;

const SNAP_THRESHOLD_PX = 12;

function clearResizeSnapIndicators() {
  topbarControlsEl
    ?.querySelectorAll(".is-snap-match")
    .forEach((el) => el.classList.remove("is-snap-match"));
  topbarControlsEl
    ?.querySelectorAll(".resize-snap-badge")
    .forEach((el) => el.remove());
}

topbarControlsEl?.addEventListener("pointerdown", (event) => {
  if (!state.layoutEditMode) return;
  const handle = event.target.closest("[data-resize-control]");
  if (!handle) return;
  event.preventDefault();
  event.stopPropagation();

  const controlId = handle.dataset.resizeControl;
  const wrapper = handle.closest(".editable-control");
  if (!wrapper) return;

  const rect = wrapper.getBoundingClientRect();
  const peers = Array.from(
    topbarControlsEl.querySelectorAll(".editable-control")
  )
    .filter(
      (el) =>
        el !== wrapper && !el.classList.contains("is-module-hidden")
    )
    .map((el) => {
      const r = el.getBoundingClientRect();
      return {
        el,
        width: Math.round(r.width),
        height: Math.round(r.height),
      };
    });

  const badge = document.createElement("span");
  badge.className = "resize-snap-badge";
  badge.textContent = `${Math.round(rect.width)} x ${Math.round(rect.height)} px`;
  wrapper.appendChild(badge);

  activeResize = {
    controlId,
    wrapper,
    badge,
    peers,
    startX: event.clientX,
    startY: event.clientY,
    startW: rect.width,
    startH: rect.height,
  };
  wrapper.draggable = false;
});

window.addEventListener("pointermove", (event) => {
  if (!activeResize) return;
  let nextW = Math.round(
    Math.max(64, Math.min(380, activeResize.startW + (event.clientX - activeResize.startX)))
  );
  let nextH = Math.round(
    Math.max(26, Math.min(84, activeResize.startH + (event.clientY - activeResize.startY)))
  );

  let snappedW = false;
  let snappedH = false;
  let bestWDiff = SNAP_THRESHOLD_PX + 1;
  let bestHDiff = SNAP_THRESHOLD_PX + 1;

  activeResize.peers.forEach((peer) => {
    const wDiff = Math.abs(nextW - peer.width);
    if (wDiff <= SNAP_THRESHOLD_PX && wDiff < bestWDiff) {
      bestWDiff = wDiff;
      nextW = peer.width;
      snappedW = true;
    }
    const hDiff = Math.abs(nextH - peer.height);
    if (hDiff <= SNAP_THRESHOLD_PX && hDiff < bestHDiff) {
      bestHDiff = hDiff;
      nextH = peer.height;
      snappedH = true;
    }
  });

  activeResize.wrapper.style.width = `${nextW}px`;
  activeResize.wrapper.style.height = `${nextH}px`;
  state.layout.controlSizes[activeResize.controlId] = {
    width: nextW,
    height: nextH,
  };

  // Highlight matching neighbor buttons
  let anyMatch = false;
  activeResize.peers.forEach((peer) => {
    const matches =
      (snappedW && peer.width === nextW) ||
      (snappedH && peer.height === nextH);
    peer.el.classList.toggle("is-snap-match", matches);
    if (matches) anyMatch = true;
  });
  activeResize.wrapper.classList.toggle("is-snap-match", anyMatch);

  if (activeResize.badge) {
    let snapNote = "";
    if (snappedW && snappedH) snapNote = " · Gleiche Größe";
    else if (snappedW) snapNote = " · Gleiche Breite";
    else if (snappedH) snapNote = " · Gleiche Höhe";
    activeResize.badge.textContent = `${nextW} x ${nextH} px${snapNote}`;
    activeResize.badge.classList.toggle("is-snapped", anyMatch);
  }
});

window.addEventListener("pointerup", () => {
  if (!activeResize) return;
  if (state.layoutEditMode) {
    activeResize.wrapper.draggable = true;
  }
  clearResizeSnapIndicators();
  activeResize = null;
});

topbarControlsEl?.addEventListener("dragstart", (event) => {
  if (!state.layoutEditMode || activeResize) {
    event.preventDefault();
    return;
  }
  if (event.target.closest("[data-resize-control]")) {
    event.preventDefault();
    return;
  }
  const ctrlEl = event.target.closest(".editable-control");
  if (!ctrlEl) return;
  draggedControlId = ctrlEl.dataset.controlId;
  ctrlEl.classList.add("is-dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", `control:${draggedControlId}`);
});

topbarControlsEl?.addEventListener("dragover", (event) => {
  if (!state.layoutEditMode || !draggedControlId) return;
  const targetCtrl = event.target.closest(".editable-control");
  if (!targetCtrl || targetCtrl.dataset.controlId === draggedControlId) return;
  event.preventDefault();
  topbarControlsEl
    .querySelectorAll(".is-drop-left, .is-drop-right")
    .forEach((el) => el.classList.remove("is-drop-left", "is-drop-right"));
  const rect = targetCtrl.getBoundingClientRect();
  const isLeft = event.clientX < rect.left + rect.width / 2;
  targetCtrl.classList.add(isLeft ? "is-drop-left" : "is-drop-right");
});

topbarControlsEl?.addEventListener("drop", (event) => {
  if (!state.layoutEditMode || !draggedControlId) return;
  const targetCtrl = event.target.closest(".editable-control");
  if (!targetCtrl || targetCtrl.dataset.controlId === draggedControlId) return;
  event.preventDefault();

  const targetId = targetCtrl.dataset.controlId;
  const rect = targetCtrl.getBoundingClientRect();
  const insertBefore = event.clientX < rect.left + rect.width / 2;

  const nextOrder = state.layout.controlOrder.filter(
    (id) => id !== draggedControlId
  );
  const targetIdx = nextOrder.indexOf(targetId);
  nextOrder.splice(insertBefore ? targetIdx : targetIdx + 1, 0, draggedControlId);
  state.layout.controlOrder = nextOrder;
  applyControlLayout();
});

topbarControlsEl?.addEventListener("dragend", () => {
  draggedControlId = null;
  topbarControlsEl
    .querySelectorAll(".is-dragging, .is-drop-left, .is-drop-right")
    .forEach((el) =>
      el.classList.remove("is-dragging", "is-drop-left", "is-drop-right")
    );
});

document.getElementById("equalize-buttons-btn")?.addEventListener("click", () => {
  if (!topbarControlsEl) return;
  const visibleControls = Array.from(
    topbarControlsEl.querySelectorAll(".editable-control")
  ).filter((el) => !el.classList.contains("is-module-hidden"));
  if (!visibleControls.length) return;
  const maxH = Math.max(
    ...visibleControls.map((el) => Math.round(el.getBoundingClientRect().height))
  );
  visibleControls.forEach((el) => {
    const ctrlId = el.dataset.controlId;
    const currentW = Math.round(el.getBoundingClientRect().width);
    el.style.height = `${maxH}px`;
    state.layout.controlSizes[ctrlId] = {
      width: state.layout.controlSizes[ctrlId]?.width || currentW,
      height: maxH,
    };
  });
  showSyncBanner(`Alle sichtbaren Buttons auf ${maxH} px Höhe angeglichen.`, "success");
});

document.getElementById("reset-layout-btn")?.addEventListener("click", () => {
  state.layout = createDefaultLayout();
  state.cardUi.clear();
  saveLayoutConfig(state.layout);
  applyPageLayout();
  renderBoard();
  showSyncBanner("Standard-Layout wiederhergestellt.", "success");
});

layoutRootEl?.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-layout-action]");
  if (!btn) return;
  const action = btn.dataset.layoutAction;
  const modId = btn.dataset.moduleId;
  if (!modId) return;

  if (action === "move-up") {
    moveModuleInOrder(modId, -1);
  } else if (action === "move-down") {
    moveModuleInOrder(modId, 1);
  } else if (action === "toggle-visible") {
    state.layout.moduleVisible[modId] = !state.layout.moduleVisible[modId];
    applyPageLayout();
  }
});

// Drag & Drop for top-level modules
let draggedModuleId = null;

layoutRootEl?.addEventListener("dragstart", (event) => {
  if (!state.layoutEditMode) return;
  if (event.target.closest(".spot-card")) return;
  const modEl = event.target.closest(".layout-module");
  if (!modEl) return;
  draggedModuleId = modEl.dataset.moduleId;
  modEl.classList.add("is-dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", `module:${draggedModuleId}`);
});

layoutRootEl?.addEventListener("dragover", (event) => {
  if (!state.layoutEditMode || !draggedModuleId) return;
  const targetMod = event.target.closest(".layout-module");
  if (!targetMod || targetMod.dataset.moduleId === draggedModuleId) return;
  event.preventDefault();
  layoutRootEl
    .querySelectorAll(".is-drop-before, .is-drop-after")
    .forEach((el) => el.classList.remove("is-drop-before", "is-drop-after"));
  const rect = targetMod.getBoundingClientRect();
  const isBefore = event.clientY < rect.top + rect.height / 2;
  targetMod.classList.add(isBefore ? "is-drop-before" : "is-drop-after");
});

layoutRootEl?.addEventListener("drop", (event) => {
  if (!state.layoutEditMode || !draggedModuleId) return;
  const targetMod = event.target.closest(".layout-module");
  if (!targetMod || targetMod.dataset.moduleId === draggedModuleId) return;
  event.preventDefault();

  const targetId = targetMod.dataset.moduleId;
  const rect = targetMod.getBoundingClientRect();
  const insertBefore = event.clientY < rect.top + rect.height / 2;

  const nextOrder = state.layout.moduleOrder.filter((id) => id !== draggedModuleId);
  const targetIdx = nextOrder.indexOf(targetId);
  nextOrder.splice(insertBefore ? targetIdx : targetIdx + 1, 0, draggedModuleId);
  state.layout.moduleOrder = nextOrder;
  applyPageLayout();
});

layoutRootEl?.addEventListener("dragend", () => {
  draggedModuleId = null;
  layoutRootEl
    .querySelectorAll(".is-dragging, .is-drop-before, .is-drop-after")
    .forEach((el) =>
      el.classList.remove("is-dragging", "is-drop-before", "is-drop-after")
    );
});

// Drag & Drop for individual SpotCards inside spot-board
let draggedSpotId = null;

boardEl.addEventListener("dragstart", (event) => {
  if (!state.layoutEditMode) return;
  const card = event.target.closest(".spot-card");
  if (!card) return;
  event.stopPropagation();
  draggedSpotId = Number(card.dataset.spotId);
  card.classList.add("is-dragging");
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", `spot:${draggedSpotId}`);
});

boardEl.addEventListener("dragover", (event) => {
  if (!state.layoutEditMode || draggedSpotId === null) return;
  const targetCard = event.target.closest(".spot-card");
  if (!targetCard || Number(targetCard.dataset.spotId) === draggedSpotId) return;
  event.preventDefault();
  event.stopPropagation();
  boardEl
    .querySelectorAll(".is-drop-before, .is-drop-after")
    .forEach((el) => el.classList.remove("is-drop-before", "is-drop-after"));
  const rect = targetCard.getBoundingClientRect();
  const isBefore = event.clientY < rect.top + rect.height / 2;
  targetCard.classList.add(isBefore ? "is-drop-before" : "is-drop-after");
});

boardEl.addEventListener("drop", (event) => {
  if (!state.layoutEditMode || draggedSpotId === null) return;
  const targetCard = event.target.closest(".spot-card");
  if (!targetCard || Number(targetCard.dataset.spotId) === draggedSpotId) return;
  event.preventDefault();
  event.stopPropagation();

  const targetId = Number(targetCard.dataset.spotId);
  const rect = targetCard.getBoundingClientRect();
  const insertBefore = event.clientY < rect.top + rect.height / 2;

  const orderedIds = getOrderedSpots()
    .map((item) => item.spot.id)
    .filter((id) => id !== draggedSpotId);
  const targetIdx = orderedIds.indexOf(targetId);
  orderedIds.splice(insertBefore ? targetIdx : targetIdx + 1, 0, draggedSpotId);
  state.layout.spotOrder = orderedIds;
  state.layout.spotSort = "manual";
  if (spotSortSelectEl) spotSortSelectEl.value = "manual";
  renderBoard();
});

boardEl.addEventListener("dragend", () => {
  draggedSpotId = null;
  boardEl
    .querySelectorAll(".is-dragging, .is-drop-before, .is-drop-after")
    .forEach((el) =>
      el.classList.remove("is-dragging", "is-drop-before", "is-drop-after")
    );
});

applyPageLayout();
fetchBoard();
fetchLiveRecommendation();
