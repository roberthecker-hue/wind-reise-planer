export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function getWindTierClass(knots) {
  if (knots === null || knots === undefined || Number.isNaN(Number(knots))) {
    return "wind-tier-none";
  }
  const value = Number(knots);
  if (value < 10) return "wind-tier-calm";
  if (value < 14) return "wind-tier-light";
  if (value < 18) return "wind-tier-good";
  if (value < 23) return "wind-tier-strong";
  return "wind-tier-gale";
}

export function formatKnots(knots) {
  if (knots === null || knots === undefined) return "-";
  const num = Number(knots);
  return Number.isInteger(num) ? String(num) : num.toFixed(1);
}

export function formatNumber(value, suffix = "", digits = 1) {
  if (value === null || value === undefined) return "-";
  const num = Number(value);
  const formatted = Number.isInteger(num) && digits === 0 ? String(num) : num.toFixed(digits);
  return `${formatted}${suffix}`;
}

export function formatDurationHHMM(totalMinutes) {
  if (totalMinutes === null || totalMinutes === undefined || Number.isNaN(Number(totalMinutes))) {
    return "--:--";
  }
  const mins = Math.max(0, Math.round(Number(totalMinutes)));
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function buildGoogleMapsDirectionsUrl({ lat = null, lon = null, query = "" } = {}) {
  const hasCoords =
    lat !== null &&
    lat !== undefined &&
    lon !== null &&
    lon !== undefined &&
    !Number.isNaN(Number(lat)) &&
    !Number.isNaN(Number(lon));
  const destination = hasCoords
    ? `${Number(lat)},${Number(lon)}`
    : String(query || "").trim();
  if (!destination) {
    return "https://www.google.com/maps";
  }
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(destination)}&travelmode=driving`;
}

export function renderWingfoilIcon(status) {
  if (status === "good") {
    return `
      <span class="status-icon" title="Wingfoil geeignet">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-label="Geeignet">
          <circle cx="9" cy="9" r="8" fill="#DCFCE7" />
          <path d="M5.6 9.2l2.2 2.2 4.6-4.8" stroke="#16A34A" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </span>
    `;
  }
  if (status === "marginal") {
    return `
      <span class="status-icon" title="Grenzwertig">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-label="Grenzwertig">
          <circle cx="9" cy="9" r="8" fill="#FEF3C7" />
          <circle cx="9" cy="9" r="3.5" fill="#EA8C1E" />
        </svg>
      </span>
    `;
  }
  if (status === "none") {
    return `
      <span class="status-icon" title="Kein Wingfoil-Wind">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-label="Nicht geeignet">
          <circle cx="9" cy="9" r="8" fill="#F1F5F9" />
          <path d="M6.5 6.5l5 5M11.5 6.5l-5 5" stroke="#94A3B8" stroke-width="1.6" stroke-linecap="round" />
        </svg>
      </span>
    `;
  }
  return `<span class="muted-dash" title="nicht geloggt">-</span>`;
}

export function renderDirectionArrow(dirLabel, deg) {
  if (!dirLabel && (deg === null || deg === undefined)) {
    return `<span class="muted-dash" title="nicht geloggt">-</span>`;
  }
  const rotation = deg !== null && deg !== undefined ? (deg + 180) % 360 : 0;
  const label = escapeHtml(dirLabel || "");
  return `
    <span class="dir-cell" title="${label || "Richtung"}">
      <span class="dir-arrow" style="transform: rotate(${rotation}deg);" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
          <path d="M7 11.5V2.5M7 2.5L3.8 5.7M7 2.5l3.2 3.2" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </span>
      <span>${label}</span>
    </span>
  `;
}

export function formatAlertLabel(status) {
  if (status === "active") return "Aktiv";
  return "Pausiert";
}

export function nextAlertStatus(current) {
  if (current === "active") return "off";
  return "active";
}

export function formatTempRange(maxC, minC) {
  if (maxC === null || maxC === undefined) {
    if (minC === null || minC === undefined) {
      return `<span class="muted-dash" title="nicht geloggt">-</span>`;
    }
    return `<span class="temp-range">${Math.round(Number(minC))}&deg;</span>`;
  }
  const maxRounded = Math.round(Number(maxC));
  if (minC === null || minC === undefined) {
    return `<span class="temp-range"><strong>${maxRounded}&deg;</strong></span>`;
  }
  const minRounded = Math.round(Number(minC));
  return `<span class="temp-range"><strong>${maxRounded}&deg;</strong><span class="temp-sep">/</span><span class="temp-min">${minRounded}&deg;</span></span>`;
}

export function formatSingleTemp(tempC) {
  if (tempC === null || tempC === undefined) {
    return `<span class="muted-dash" title="nicht geloggt">-</span>`;
  }
  return `<span class="temp-single">${Math.round(Number(tempC))}&deg;</span>`;
}

export function formatWaterTempLine(waterTempC) {
  if (waterTempC === null || waterTempC === undefined) {
    return "";
  }
  const formatted = Number(waterTempC).toFixed(1).replace(".", ",");
  return `
    <span class="water-temp-line" title="Wassertemperatur: ${formatted} C">
      <svg width="11" height="8" viewBox="0 0 12 8" fill="none" aria-hidden="true">
        <path d="M1 5.2c1.2-1.4 2.4-1.4 3.6 0 1.2 1.4 2.4 1.4 3.6 0 1-1.1 1.9-1.3 2.8-.5" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" />
      </svg>
      <span>${formatted}&deg;</span>
    </span>
  `;
}

export function renderWeatherIcon(code, label = "") {
  if (code === null || code === undefined) {
    return `<span class="muted-dash" title="nicht geloggt">-</span>`;
  }
  const c = Number(code);
  const title = escapeHtml(label || `Wettercode ${c}`);

  // Clear sky (0)
  if (c === 0) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <circle cx="10" cy="10" r="4" fill="#F59E0B" />
          <path d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4" stroke="#F59E0B" stroke-width="1.5" stroke-linecap="round" />
        </svg>
      </span>
    `;
  }

  // Partly cloudy (1, 2)
  if (c === 1 || c === 2) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <circle cx="7.5" cy="7.5" r="3" fill="#F59E0B" />
          <path d="M7.5 2.5v1.3M2.5 7.5h1.3M4 4l.9.9M11 4l-.9.9" stroke="#F59E0B" stroke-width="1.3" stroke-linecap="round" />
          <path d="M6.8 15.2h7.6a2.6 2.6 0 00.3-5.2A3.6 3.6 0 007.8 9a2.8 2.8 0 00-1 6.2z" fill="#CBD5E1" stroke="#64748B" stroke-width="1.2" stroke-linejoin="round" />
        </svg>
      </span>
    `;
  }

  // Overcast (3)
  if (c === 3) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M5.5 14.8h9.2a2.8 2.8 0 00.3-5.6 4.1 4.1 0 00-7.8-1.1 3 3 0 00-1.7 6.7z" fill="#CBD5E1" stroke="#64748B" stroke-width="1.2" stroke-linejoin="round" />
        </svg>
      </span>
    `;
  }

  // Fog (45, 48)
  if (c === 45 || c === 48) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M4 7h12M3 10.5h14M5 14h10" stroke="#94A3B8" stroke-width="1.6" stroke-linecap="round" />
        </svg>
      </span>
    `;
  }

  // Snow (71-77, 85-86)
  if ((c >= 71 && c <= 77) || c === 85 || c === 86) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M5.5 12.2h9a2.5 2.5 0 00.2-5 3.8 3.8 0 00-7.2-1 2.7 2.7 0 00-2 6z" fill="#E2E8F0" stroke="#64748B" stroke-width="1.2" stroke-linejoin="round" />
          <circle cx="7.5" cy="15.5" r="1.1" fill="#38BDF8" />
          <circle cx="10.5" cy="16.5" r="1.1" fill="#38BDF8" />
          <circle cx="13.2" cy="15.5" r="1.1" fill="#38BDF8" />
        </svg>
      </span>
    `;
  }

  // Thunderstorm (95-99)
  if (c >= 95) {
    return `
      <span class="weather-icon" title="${title}" aria-label="${title}">
        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
          <path d="M5.5 12h9a2.5 2.5 0 00.2-5 3.8 3.8 0 00-7.2-1 2.7 2.7 0 00-2 6z" fill="#94A3B8" stroke="#475569" stroke-width="1.2" stroke-linejoin="round" />
          <path d="M10.5 11.8L8.4 15h2.1l-.8 3 3-4h-2l.8-2.2z" fill="#F59E0B" />
        </svg>
      </span>
    `;
  }

  // Drizzle / Rain / Showers (51-67, 80-82)
  return `
    <span class="weather-icon" title="${title}" aria-label="${title}">
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
        <path d="M5.5 12.2h9a2.5 2.5 0 00.2-5 3.8 3.8 0 00-7.2-1 2.7 2.7 0 00-2 6z" fill="#CBD5E1" stroke="#64748B" stroke-width="1.2" stroke-linejoin="round" />
        <path d="M7.5 14.5l-.8 2.2M10.5 14.5l-.8 2.2M13.5 14.5l-.8 2.2" stroke="#2563EB" stroke-width="1.4" stroke-linecap="round" />
      </svg>
    </span>
  `;
}
