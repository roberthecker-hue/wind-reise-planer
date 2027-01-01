import {
  buildGoogleMapsDirectionsUrl,
  escapeHtml,
  formatAlertLabel,
  formatDurationHHMM,
  formatNumber,
} from "../utils.js?v=20261227a";
import { renderForecastMatrix } from "./ForecastMatrix.js?v=20261220k";
import { renderHourlyDrawer } from "./HourlyDrawer.js?v=20261220k";
import { renderLiveWindChart } from "./LiveWindChart.js?v=20261221g";

const MAPS_PIN_SVG = `
  <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <path d="M8 14s4.5-4.1 4.5-7.6a4.5 4.5 0 10-9 0C3.5 9.9 8 14 8 14z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" />
    <circle cx="8" cy="6.4" r="1.5" stroke="currentColor" stroke-width="1.3" />
  </svg>
`;

const EXTERNAL_LINK_SVG = `
  <svg width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
    <path d="M6.5 3.5H4a1.5 1.5 0 00-1.5 1.5v7A1.5 1.5 0 004 13.5h7a1.5 1.5 0 001.5-1.5V9.5M9.5 2.5h4v4M13.5 2.5L7.5 8.5" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />
  </svg>
`;

function renderSpotInfoDrawer(spot, { isOpen, overnightLoading }) {
  if (!isOpen) return "";

  const spotMapsUrl = buildGoogleMapsDirectionsUrl({
    lat: spot.latitude,
    lon: spot.longitude,
    query: spot.name,
  });
  const coordsText =
    spot.latitude !== null &&
    spot.latitude !== undefined &&
    spot.longitude !== null &&
    spot.longitude !== undefined
      ? `${Number(spot.latitude).toFixed(4)}, ${Number(spot.longitude).toFixed(4)}`
      : "Koordinaten noch nicht gespeichert";

  const hasOvernightTip = Boolean(
    spot.overnight_spot_name || spot.overnight_spot_info
  );

  let overnightContent = "";
  if (hasOvernightTip) {
    const distParts = [];
    if (
      spot.overnight_distance_km !== null &&
      spot.overnight_distance_km !== undefined
    ) {
      distParts.push(
        `${formatNumber(spot.overnight_distance_km, " km", 1).replace(".", ",")}`
      );
    }
    if (
      spot.overnight_drive_minutes !== null &&
      spot.overnight_drive_minutes !== undefined
    ) {
      distParts.push(`${spot.overnight_drive_minutes} Min.`);
    }
    const distBadge = distParts.length
      ? `<span class="spot-info-dist-badge">${escapeHtml(distParts.join(" · "))} vom Spot</span>`
      : "";

    const overnightMapsUrl = buildGoogleMapsDirectionsUrl({
      lat: spot.overnight_spot_lat,
      lon: spot.overnight_spot_lon,
      query: [spot.overnight_spot_name, spot.name].filter(Boolean).join(" "),
    });

    const copyBtn = spot.overnight_spot_name
      ? `<button type="button" class="spot-info-secondary-btn" data-action="copy-overnight-name" data-spot-id="${spot.id}">Kopieren</button>`
      : "";

    overnightContent = `
      <div class="spot-info-box-head">
        <span class="spot-info-kicker">Übernachtungsempfehlung</span>
        ${distBadge}
      </div>
      <div class="spot-info-primary">${escapeHtml(spot.overnight_spot_name || "Stellplatz-Hinweis")}</div>
      ${spot.overnight_spot_info ? `<div class="spot-info-meta">${escapeHtml(spot.overnight_spot_info)}</div>` : ""}
      <div class="spot-info-actions">
        <a
          class="spot-info-maps-btn"
          href="${escapeHtml(overnightMapsUrl)}"
          target="_blank"
          rel="noopener noreferrer"
        >
          ${MAPS_PIN_SVG}
          <span>Anfahrt (Google Maps)</span>
          ${EXTERNAL_LINK_SVG}
        </a>
        ${copyBtn}
        <button
          type="button"
          class="spot-info-secondary-btn"
          data-action="fetch-overnight-tip"
          data-spot-id="${spot.id}"
          ${overnightLoading ? "disabled" : ""}
        >${overnightLoading ? "Suche..." : "Neu suchen"}</button>
      </div>
    `;
  } else {
    overnightContent = `
      <div class="spot-info-box-head">
        <span class="spot-info-kicker">Übernachtungsempfehlung</span>
      </div>
      <div class="spot-info-meta">
        Noch kein Stellplatz oder Campingplatz gespeichert. Ermittle automatisch den nächsten Platz inkl. Entfernung zum Spot.
      </div>
      <div class="spot-info-actions">
        <button
          type="button"
          class="spot-info-load-btn"
          data-action="fetch-overnight-tip"
          data-spot-id="${spot.id}"
          ${overnightLoading ? "disabled" : ""}
        >${overnightLoading ? "Suche Stellplatz..." : "Übernachtungsempfehlung laden"}</button>
      </div>
    `;
  }

  return `
    <div class="spot-info-drawer">
      <div class="spot-info-grid">
        <div class="spot-info-box">
          <div class="spot-info-box-head">
            <span class="spot-info-kicker">Anfahrt zum Spot</span>
            <span class="spot-info-dist-badge">${formatDurationHHMM(spot.drive_minutes_from_hh)} h ab HH</span>
          </div>
          <div class="spot-info-primary">${escapeHtml(spot.name)}</div>
          <div class="spot-info-meta">${escapeHtml(coordsText)}</div>
          <div class="spot-info-actions">
            <a
              class="spot-info-maps-btn"
              href="${escapeHtml(spotMapsUrl)}"
              target="_blank"
              rel="noopener noreferrer"
            >
              ${MAPS_PIN_SVG}
              <span>Anfahrt (Google Maps)</span>
              ${EXTERNAL_LINK_SVG}
            </a>
          </div>
        </div>

        <div class="spot-info-box">
          ${overnightContent}
        </div>
      </div>
    </div>
  `;
}

export function renderSpotCard(item, uiState, layoutEditMode = false, trafficInfo = null) {
  const { spot, daily_matrix: dailyMatrix, live_wind: liveWind, swell_available: swellAvailable } = item;
  const activeDate = uiState.activeDate || item.active_date;
  const activeDay =
    (dailyMatrix || []).find((col) => col.date === activeDate) ||
    (dailyMatrix || [])[0] ||
    null;

  const spotVisible = uiState.spotVisible ?? true;
  const matrixVisible = uiState.matrixVisible ?? true;
  const showSwell = uiState.showSwell ?? swellAvailable;
  const hourlyOpen = Boolean(uiState.hourlyOpen);
  const liveVisible = uiState.liveVisible ?? true;
  const menuOpen = Boolean(uiState.menuOpen);
  const trafficOpen = Boolean(uiState.trafficOpen);
  const infoOpen = Boolean(uiState.infoOpen);
  const overnightLoading = Boolean(uiState.overnightLoading);

  const busLabel = spot.bus_overnight_ok ? "Bus-Übernachtung ok" : "Tagestrip";
  const delayMin = trafficInfo?.estimated_delay_minutes || 0;
  const roadsText = (trafficInfo?.roads || []).join("/");
  const delayBadge =
    delayMin > 0
      ? `<button type="button" class="inline-delay-badge${trafficOpen ? " is-open" : ""}" data-action="toggle-spot-traffic" data-spot-id="${spot.id}" aria-expanded="${trafficOpen ? "true" : "false"}" title="Verkehrsmeldungen für ${escapeHtml(roadsText)} anzeigen">+${formatDurationHHMM(delayMin)} ${escapeHtml(roadsText)}</button>`
      : "";
  let trafficDetailsMarkup = "";
  if (trafficOpen && delayMin > 0 && trafficInfo) {
    const alerts = trafficInfo.alerts || [];
    const alertsMarkup = alerts.length
      ? alerts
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
          .join("")
      : `<div class="muted-text">Aktuell liegen keine einzelnen Detailmeldungen für diesen Korridor vor.</div>`;

    trafficDetailsMarkup = `
      <div class="traffic-details spot-traffic-details">
        <div class="spot-traffic-header">
          <span>Verkehr ab HH (${escapeHtml(roadsText)} · +${formatDurationHHMM(delayMin)} Puffer)</span>
          <button type="button" class="spot-traffic-close" data-action="toggle-spot-traffic" data-spot-id="${spot.id}">Schließen</button>
        </div>
        ${alertsMarkup}
      </div>
    `;
  }
  const hiddenClass = spotVisible ? "" : " is-module-hidden";
  const draggableAttr = layoutEditMode ? ' draggable="true"' : "";

  return `
    <article class="spot-card${hiddenClass}" data-spot-id="${spot.id}"${draggableAttr}>
      <div class="spot-edit-bar">
        <div class="module-edit-left">
          <span class="drag-grip" title="Spot-Karte verschieben" aria-hidden="true">
            <svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor">
              <circle cx="4.5" cy="3" r="1.2" /><circle cx="9.5" cy="3" r="1.2" />
              <circle cx="4.5" cy="7" r="1.2" /><circle cx="9.5" cy="7" r="1.2" />
              <circle cx="4.5" cy="11" r="1.2" /><circle cx="9.5" cy="11" r="1.2" />
            </svg>
          </span>
          <span class="module-edit-title">Spot-Karte: ${escapeHtml(spot.name)}</span>
        </div>
        <div class="module-edit-actions">
          <button type="button" class="mini-btn" data-action="move-spot-up" data-spot-id="${spot.id}">Hoch</button>
          <button type="button" class="mini-btn" data-action="move-spot-down" data-spot-id="${spot.id}">Runter</button>
          <button type="button" class="mini-btn ${spotVisible ? "" : "is-off"}" data-action="toggle-spot-visible" data-spot-id="${spot.id}">${spotVisible ? "Karte: An" : "Karte: Aus"}</button>
          <button type="button" class="mini-btn ${matrixVisible ? "" : "is-off"}" data-action="toggle-matrix" data-spot-id="${spot.id}">${matrixVisible ? "Matrix: An" : "Matrix: Aus"}</button>
          <button type="button" class="mini-btn ${showSwell ? "" : "is-off"}" data-action="toggle-swell" data-spot-id="${spot.id}">${showSwell ? "Swell: An" : "Swell: Aus"}</button>
          <button type="button" class="mini-btn ${liveVisible ? "" : "is-off"}" data-action="toggle-live" data-spot-id="${spot.id}">${liveVisible ? "Live-Wind: An" : "Live-Wind: Aus"}</button>
        </div>
      </div>
      <header class="spot-card-header">
        <div class="spot-title-group">
          <div class="spot-title-row">
            <h2 class="spot-name">${escapeHtml(spot.name)}</h2>
            <span class="region-tag">${escapeHtml(spot.region)}</span>
          </div>
          <div class="spot-meta-line">
            <span>${formatDurationHHMM(spot.drive_minutes_from_hh)} h ab HH</span>
            <span>ab ${spot.min_knots} kn</span>
            <span>Rtg: ${escapeHtml(spot.best_wind_dirs)}</span>
            <span>${busLabel}</span>
            ${delayBadge}
          </div>
        </div>

        <div class="spot-actions">
          <button
            type="button"
            class="info-pill${infoOpen ? " is-open" : ""}"
            data-action="toggle-spot-info"
            data-spot-id="${spot.id}"
            aria-expanded="${infoOpen ? "true" : "false"}"
            title="Anfahrt & Übernachtungsempfehlung anzeigen"
          >
            ${MAPS_PIN_SVG}
            <span>Infos</span>
          </button>

          <button
            type="button"
            class="alert-pill"
            data-action="cycle-alert"
            data-spot-id="${spot.id}"
            data-status="${escapeHtml(spot.alert_status)}"
            title="Alert-Status umschalten"
          >
            <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <path d="M8 2a4 4 0 00-4 4v2.6L2.8 11h10.4L12 8.6V6a4 4 0 00-4-4zM6.5 12.5a1.5 1.5 0 003 0" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <span>${escapeHtml(formatAlertLabel(spot.alert_status))}</span>
          </button>

          <button
            type="button"
            class="icon-btn"
            data-action="toggle-menu"
            data-spot-id="${spot.id}"
            aria-label="Spot-Menü öffnen"
            aria-expanded="${menuOpen ? "true" : "false"}"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <circle cx="3.5" cy="8" r="1.3" />
              <circle cx="8" cy="8" r="1.3" />
              <circle cx="12.5" cy="8" r="1.3" />
            </svg>
          </button>

          ${
            menuOpen
              ? `
                <div class="spot-menu" role="menu">
                  <button type="button" class="spot-menu-item" data-action="toggle-spot-info" data-spot-id="${spot.id}">
                    ${infoOpen ? "Spot-Infos ausblenden" : "Spot-Infos (Anfahrt & Stellplatz)"}
                  </button>
                  <button type="button" class="spot-menu-item" data-action="edit-spot" data-spot-id="${spot.id}">
                    Spot bearbeiten
                  </button>
                  <button type="button" class="spot-menu-item" data-action="sync-spot" data-spot-id="${spot.id}">
                    Live-Daten synchronisieren
                  </button>
                  <button type="button" class="spot-menu-item" data-action="toggle-hourly" data-spot-id="${spot.id}">
                    ${hourlyOpen ? "Stundentabelle zuklappen" : "Stundentabelle aufklappen"}
                  </button>
                  <button type="button" class="spot-menu-item" data-action="toggle-swell" data-spot-id="${spot.id}">
                    ${showSwell ? "Swell-Zeilen ausblenden" : "Swell-Zeilen einblenden"}
                  </button>
                  <button type="button" class="spot-menu-item" data-action="toggle-live" data-spot-id="${spot.id}">
                    ${liveVisible ? "Live-Wind ausblenden" : "Live-Wind einblenden"}
                  </button>
                  <button type="button" class="spot-menu-item is-danger" data-action="delete-spot" data-spot-id="${spot.id}">
                    Spot löschen
                  </button>
                </div>
              `
              : ""
          }
        </div>
      </header>

      ${renderSpotInfoDrawer(spot, { isOpen: infoOpen, overnightLoading })}

      ${trafficDetailsMarkup}

      ${
        matrixVisible
          ? renderForecastMatrix({
              spotId: spot.id,
              dailyMatrix,
              activeDate,
              showSwell,
            })
          : ""
      }

      ${
        matrixVisible && activeDay
          ? `
            <div class="matrix-bar">
              <span>Aktiver Tag: <strong>${escapeHtml(activeDay.label)}</strong> (${escapeHtml(activeDay.date)})</span>
              <button
                type="button"
                class="drawer-toggle-btn"
                data-action="toggle-hourly"
                data-spot-id="${spot.id}"
              >
                ${hourlyOpen ? "Stundenwerte ausblenden" : "Stundenwerte 10-20 Uhr"}
              </button>
            </div>
          `
          : ""
      }

      ${
        matrixVisible
          ? renderHourlyDrawer({
              dayColumn: activeDay,
              isOpen: hourlyOpen,
              showSwell,
            })
          : ""
      }

      ${renderLiveWindChart({
        liveWind,
        isVisible: liveVisible,
      })}
    </article>
  `;
}
