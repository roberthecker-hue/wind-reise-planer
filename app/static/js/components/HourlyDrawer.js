import {
  escapeHtml,
  formatKnots,
  formatSingleTemp,
  formatWaterTempLine,
  getWindTierClass,
  renderDirectionArrow,
  renderWeatherIcon,
  renderWingfoilIcon,
} from "../utils.js?v=20261220k";
import { renderSwellRows } from "./SwellRows.js";

export function renderHourlyDrawer({ dayColumn, isOpen, showSwell }) {
  if (!isOpen || !dayColumn) {
    return "";
  }

  const slots = dayColumn.hourly || [];
  const loggedCount = slots.filter((s) => s.data_status === "ok").length;

  const hourHeaders = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      return `<th scope="col" class="${cls}">${escapeHtml(slot.label.slice(0, 2))}</th>`;
    })
    .join("");

  const weatherCells = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      const iconHtml = renderWeatherIcon(slot.weather_code, slot.weather_label);
      const tempHtml = formatSingleTemp(slot.temp_c);
      const waterHtml = formatWaterTempLine(slot.water_temp_c);
      return `<td class="${cls}"><div class="weather-hour-cell">${iconHtml}${tempHtml}${waterHtml}</div></td>`;
    })
    .join("");

  const statusCells = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      return `<td class="${cls}">${renderWingfoilIcon(slot.wingfoil_status)}</td>`;
    })
    .join("");

  const windCells = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      const tier = getWindTierClass(slot.wind_knots);
      return `<td class="${cls}"><span class="wind-badge ${tier}">${formatKnots(slot.wind_knots)}</span></td>`;
    })
    .join("");

  const gustCells = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      const tier = getWindTierClass(slot.gust_knots);
      return `<td class="${cls}"><span class="wind-badge ${tier}">${formatKnots(slot.gust_knots)}</span></td>`;
    })
    .join("");

  const dirCells = slots
    .map((slot) => {
      const cls = slot.is_daylight === false ? "is-night-col" : "";
      return `<td class="${cls}">${renderDirectionArrow(slot.wind_dir, slot.wind_dir_deg)}</td>`;
    })
    .join("");

  const swellMarkup = showSwell ? renderSwellRows(slots, null) : "";

  const daylightInfo =
    dayColumn.sunrise && dayColumn.sunset
      ? `Tageslicht ${dayColumn.sunrise}-${dayColumn.sunset} · `
      : "";
  const statusNote =
    loggedCount === 0
      ? "Für diesen Tag sind nur Tageswerte vorhanden (Stundenwerte: nicht geloggt)."
      : `${daylightInfo}${dayColumn.max_consecutive_wind_hours || 0} Std. am Stück bei Tageslicht`;

  return `
    <div class="hourly-drawer">
      <div class="hourly-drawer-header">
        <span class="hourly-drawer-title">Stundentabelle ${escapeHtml(dayColumn.label)} (${escapeHtml(dayColumn.date)})</span>
        <span class="muted-text">${escapeHtml(statusNote)}</span>
      </div>
      <div class="hourly-scroll">
        <table class="hourly-table" aria-label="Stundentabelle 10 bis 20 Uhr">
          <thead>
            <tr>
              <th scope="col" class="row-label">Uhr (10-20)</th>
              ${hourHeaders}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row" class="row-label">Wetter</th>
              ${weatherCells}
            </tr>
            <tr>
              <th scope="row" class="row-label">Wingfoil</th>
              ${statusCells}
            </tr>
            <tr class="wind-row-highlight">
              <th scope="row" class="row-label">Wind (kn)</th>
              ${windCells}
            </tr>
            <tr>
              <th scope="row" class="row-label">Böen (kn)</th>
              ${gustCells}
            </tr>
            <tr>
              <th scope="row" class="row-label">Richtung</th>
              ${dirCells}
            </tr>
            ${swellMarkup}
          </tbody>
        </table>
      </div>
    </div>
  `;
}
