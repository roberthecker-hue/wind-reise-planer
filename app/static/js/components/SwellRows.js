import { formatNumber, renderDirectionArrow } from "../utils.js";

export function renderSwellRows(columns, activeDate = null) {
  if (!columns || columns.length === 0) {
    return "";
  }

  const heightCells = columns
    .map((col) => {
      const isActive = activeDate && col.date === activeDate ? "is-active-col" : "";
      const val =
        col.wave_height_m !== null && col.wave_height_m !== undefined
          ? `<span class="swell-value">${formatNumber(col.wave_height_m, " m", 1)}</span>`
          : `<span class="muted-dash" title="nicht geloggt">-</span>`;
      return `<td class="${isActive}">${val}</td>`;
    })
    .join("");

  const periodCells = columns
    .map((col) => {
      const isActive = activeDate && col.date === activeDate ? "is-active-col" : "";
      const val =
        col.wave_period_s !== null && col.wave_period_s !== undefined
          ? `<span class="swell-value">${formatNumber(col.wave_period_s, " s", 0)}</span>`
          : `<span class="muted-dash" title="nicht geloggt">-</span>`;
      return `<td class="${isActive}">${val}</td>`;
    })
    .join("");

  const dirCells = columns
    .map((col) => {
      const isActive = activeDate && col.date === activeDate ? "is-active-col" : "";
      return `<td class="${isActive}">${renderDirectionArrow(col.wave_dir, col.wave_dir_deg)}</td>`;
    })
    .join("");

  return `
    <tr>
      <th scope="row" class="row-label swell-row-label">Welle (m)</th>
      ${heightCells}
    </tr>
    <tr>
      <th scope="row" class="row-label swell-row-label">W. Per. (s)</th>
      ${periodCells}
    </tr>
    <tr>
      <th scope="row" class="row-label swell-row-label">W. Rtg.</th>
      ${dirCells}
    </tr>
  `;
}
