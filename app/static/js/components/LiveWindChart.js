import {
  escapeHtml,
  formatKnots,
  formatNumber,
  renderDirectionArrow,
} from "../utils.js";

function buildPolylinePoints(series, key, width, height, pad, maxVal) {
  const usableW = width - pad.left - pad.right;
  const usableH = height - pad.top - pad.bottom;
  const count = series.length;

  const coords = [];
  series.forEach((pt, idx) => {
    const val = pt[key];
    if (val === null || val === undefined) return;
    const x =
      count === 1
        ? pad.left + usableW / 2
        : pad.left + (idx / (count - 1)) * usableW;
    const y = pad.top + usableH - (Number(val) / maxVal) * usableH;
    coords.push(`${x.toFixed(1)},${y.toFixed(1)}`);
  });
  return coords.join(" ");
}

function renderLiveSvg(series) {
  const width = 680;
  const height = 158;
  const pad = { top: 16, right: 24, bottom: 42, left: 34 };
  const usableW = width - pad.left - pad.right;
  const usableH = height - pad.top - pad.bottom;

  const allValues = [];
  series.forEach((pt) => {
    if (pt.wind_knots !== null && pt.wind_knots !== undefined) allValues.push(pt.wind_knots);
    if (pt.gust_knots !== null && pt.gust_knots !== undefined) allValues.push(pt.gust_knots);
    if (pt.live_knots !== null && pt.live_knots !== undefined) allValues.push(pt.live_knots);
  });
  const maxVal = Math.max(25, Math.ceil((Math.max(...allValues, 20) + 4) / 5) * 5);

  const gridTicks = [0, Math.round(maxVal / 2), maxVal];
  const gridLines = gridTicks
    .map((tick) => {
      const y = pad.top + usableH - (tick / maxVal) * usableH;
      return `
        <line x1="${pad.left}" y1="${y.toFixed(1)}" x2="${width - pad.right}" y2="${y.toFixed(1)}" stroke="#E5EAF0" stroke-width="1" />
        <text x="${pad.left - 8}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="10" fill="#8494A7">${tick}</text>
      `;
    })
    .join("");

  const windLine = buildPolylinePoints(series, "wind_knots", width, height, pad, maxVal);
  const gustLine = buildPolylinePoints(series, "gust_knots", width, height, pad, maxVal);
  const liveLine = buildPolylinePoints(series, "live_knots", width, height, pad, maxVal);

  const count = series.length;
  const xMarkers = series
    .map((pt, idx) => {
      const x =
        count === 1
          ? pad.left + usableW / 2
          : pad.left + (idx / (count - 1)) * usableW;
      const rotation =
        pt.wind_dir_deg !== null && pt.wind_dir_deg !== undefined
          ? (pt.wind_dir_deg + 180) % 360
          : 0;
      const arrowY = height - 24;
      const labelY = height - 6;

      const liveDot =
        pt.live_knots !== null && pt.live_knots !== undefined
          ? `<circle cx="${x.toFixed(1)}" cy="${(
              pad.top +
              usableH -
              (pt.live_knots / maxVal) * usableH
            ).toFixed(1)}" r="3.2" fill="#16A34A" stroke="#FFFFFF" stroke-width="1.5" />`
          : "";

      const arrow =
        pt.wind_dir_deg !== null && pt.wind_dir_deg !== undefined
          ? `<g transform="translate(${x.toFixed(1)}, ${arrowY}) rotate(${rotation})">
               <path d="M0 4.5V-4.5M0 -4.5L-2.6 -1.9M0 -4.5L2.6 -1.9" stroke="#53647A" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" fill="none" />
             </g>`
          : "";

      return `
        ${liveDot}
        ${arrow}
        <text x="${x.toFixed(1)}" y="${labelY}" text-anchor="middle" font-size="10" fill="#64748B">${escapeHtml(pt.time_label)}</text>
      `;
    })
    .join("");

  return `
    <svg class="live-chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="Live-Windverlauf">
      ${gridLines}
      ${gustLine ? `<polyline fill="none" stroke="#EA8C1E" stroke-width="1.8" stroke-dasharray="4 3" points="${gustLine}" />` : ""}
      ${windLine ? `<polyline fill="none" stroke="#2563EB" stroke-width="2" points="${windLine}" />` : ""}
      ${liveLine ? `<polyline fill="none" stroke="#16A34A" stroke-width="2.4" points="${liveLine}" />` : ""}
      ${xMarkers}
    </svg>
  `;
}

export function renderLiveWindChart({ liveWind, isVisible }) {
  if (!isVisible) {
    return "";
  }

  if (!liveWind || !liveWind.available) {
    const stationText = liveWind && liveWind.station_name
      ? escapeHtml(liveWind.station_name)
      : "Live-Station";
    const distanceText =
      liveWind && liveWind.distance_km !== null && liveWind.distance_km !== undefined
        ? `<span class="live-meta-chip">${formatNumber(liveWind.distance_km, " km", 1)}</span>`
        : "";
    return `
      <div class="live-wind-block">
        <div class="live-wind-header">
          <div class="live-station-info">
            <span class="live-dot is-offline" aria-hidden="true"></span>
            <span class="live-station-name">${stationText}</span>
            ${distanceText}
            <span class="live-meta-chip">Status: nicht geloggt</span>
          </div>
        </div>
        <div class="live-fallback">Keine Live-Wind-Messwerte für diesen Spot gespeichert.</div>
      </div>
    `;
  }

  const distChip =
    liveWind.distance_km !== null && liveWind.distance_km !== undefined
      ? `<span class="live-meta-chip">${formatNumber(liveWind.distance_km, " km", 1)}</span>`
      : "";
  const tempChip =
    liveWind.temp_c !== null && liveWind.temp_c !== undefined
      ? `<span class="live-meta-chip">${formatNumber(liveWind.temp_c, " °C", 1)}</span>`
      : "";
  const timeChip = liveWind.updated_at
    ? `<span class="live-meta-chip">${escapeHtml(liveWind.updated_at)}</span>`
    : "";
  const hasLiveSensor =
    liveWind.current_live_knots !== null &&
    liveWind.current_live_knots !== undefined;
  const sourceHintChip = hasLiveSensor
    ? ""
    : `<span class="live-meta-chip">Vorhersage (kein Sensor)</span>`;

  return `
    <div class="live-wind-block">
      <div class="live-wind-header">
        <div class="live-station-info">
          <span class="live-dot" aria-hidden="true"></span>
          <span class="live-station-name">${escapeHtml(liveWind.station_name || "Messstation")}</span>
          ${distChip}
          ${tempChip}
          ${timeChip}
          ${sourceHintChip}
        </div>
        <div class="live-badges">
          <span class="live-metric-badge">
            <span class="legend-swatch swatch-wind"></span>
            Wind ${formatKnots(liveWind.current_wind_knots)} kn
          </span>
          <span class="live-metric-badge">
            <span class="legend-swatch swatch-gust"></span>
            Böen ${formatKnots(liveWind.current_gust_knots)} kn
          </span>
          ${
            hasLiveSensor
              ? `<span class="live-metric-badge">
                  <span class="legend-swatch swatch-live"></span>
                  Live ${formatKnots(liveWind.current_live_knots)} kn
                </span>`
              : ""
          }
          <span class="live-metric-badge">
            ${renderDirectionArrow(liveWind.current_wind_dir, liveWind.current_wind_dir_deg)}
          </span>
        </div>
      </div>
      <div class="live-chart-wrap">
        ${renderLiveSvg(liveWind.series || [])}
      </div>
    </div>
  `;
}
