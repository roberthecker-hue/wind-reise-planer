import {
  escapeHtml,
  formatKnots,
  formatTempRange,
  formatWaterTempLine,
  getWindTierClass,
  renderDirectionArrow,
  renderWeatherIcon,
  renderWingfoilIcon,
} from "../utils.js?v=20261220k";
import { renderSwellRows } from "./SwellRows.js";

export function renderForecastMatrix({
  spotId,
  dailyMatrix,
  activeDate,
  showSwell,
}) {
  if (!dailyMatrix || dailyMatrix.length === 0) {
    return `
      <div class="matrix-scroll">
        <p class="live-fallback">Keine Prognosedaten vorhanden (nicht geloggt).</p>
      </div>
    `;
  }

  const headerCols = dailyMatrix
    .map((col) => {
      const isActive = col.date === activeDate;
      return `
        <th scope="col" class="${isActive ? "is-active-col" : ""}">
          <button
            type="button"
            class="day-header-btn"
            data-action="select-day"
            data-spot-id="${spotId}"
            data-date="${escapeHtml(col.date)}"
            aria-pressed="${isActive ? "true" : "false"}"
          >
            <span class="day-weekday">${escapeHtml(col.weekday_short)}</span>
            <span class="day-number">${escapeHtml(col.day_number)}</span>
          </button>
        </th>
      `;
    })
    .join("");

  const weatherCells = dailyMatrix
    .map((col) => {
      const cls = col.date === activeDate ? "is-active-col" : "";
      const iconHtml = renderWeatherIcon(col.weather_code, col.weather_label);
      const tempHtml = formatTempRange(col.temp_max_c, col.temp_min_c);
      const waterHtml = formatWaterTempLine(col.water_temp_c);
      return `
        <td class="${cls}">
          <div class="weather-day-cell">
            ${iconHtml}
            ${tempHtml}
            ${waterHtml}
          </div>
        </td>
      `;
    })
    .join("");

  const wingfoilCells = dailyMatrix
    .map((col) => {
      const cls = col.date === activeDate ? "is-active-col" : "";
      return `<td class="${cls}">${renderWingfoilIcon(col.wingfoil_status)}</td>`;
    })
    .join("");

  const windCells = dailyMatrix
    .map((col) => {
      const cls = col.date === activeDate ? "is-active-col" : "";
      const tier = getWindTierClass(col.wind_knots);
      return `<td class="${cls}"><span class="wind-badge ${tier}">${formatKnots(col.wind_knots)}</span></td>`;
    })
    .join("");

  const gustCells = dailyMatrix
    .map((col) => {
      const cls = col.date === activeDate ? "is-active-col" : "";
      const tier = getWindTierClass(col.gust_knots);
      return `<td class="${cls}"><span class="wind-badge ${tier}">${formatKnots(col.gust_knots)}</span></td>`;
    })
    .join("");

  const dirCells = dailyMatrix
    .map((col) => {
      const cls = col.date === activeDate ? "is-active-col" : "";
      return `<td class="${cls}">${renderDirectionArrow(col.wind_dir, col.wind_dir_deg)}</td>`;
    })
    .join("");

  const swellMarkup = showSwell ? renderSwellRows(dailyMatrix, activeDate) : "";

  return `
    <div class="matrix-scroll">
      <table class="forecast-table" aria-label="Mehrtages-Windprognose">
        <thead>
          <tr>
            <th scope="col" class="row-label">Tag</th>
            ${headerCols}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row" class="row-label">Wetter</th>
            ${weatherCells}
          </tr>
          <tr>
            <th scope="row" class="row-label">Wingfoil</th>
            ${wingfoilCells}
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
  `;
}
