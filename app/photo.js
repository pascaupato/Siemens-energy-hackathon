/* Photo from the technician → "conditions update" for ground control.
 *
 * DEMO: the image analysis is SIMULATED. analyzePhoto() always answers "ice on the blade", so the demo never
 * depends on a network or an API key. In production this one function calls a vision model on the server;
 * nothing else changes. A photo can only ADD a hazard report (stricter), it never turns anything into GO.
 *
 * Browser: window.FSAPhoto. Node (tests): module.exports.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.FSAPhoto = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const LABEL = {
    ice: { en: "Ice on the blade · ice-throw risk", es: "Hielo en la pala · riesgo de caída de hielo", de: "Eis am Rotorblatt · Eiswurfgefahr" },
    lightning: { en: "Lightning nearby", es: "Rayos cerca", de: "Blitze in der Nähe" },
    wind: { en: "Strong wind", es: "Viento fuerte", de: "Starker Wind" },
    rain: { en: "Rain", es: "Lluvia", de: "Regen" },
    fog: { en: "Low visibility", es: "Poca visibilidad", de: "Schlechte Sicht" },
    other: { en: "Hazard on site", es: "Peligro en el parque", de: "Gefahr vor Ort" },
  };

  /** Simulated vision model. Input: JPEG data URL. Output: {hazard, confidence 0–1, simulated: true}. */
  function analyzePhoto(dataUrl) {
    if (typeof dataUrl !== "string" || !/^data:image\/(jpeg|png|webp);base64,/.test(dataUrl)) return { hazard: "other", confidence: 0, simulated: true };
    return { hazard: "ice", confidence: 0.92, simulated: true };
  }

  /** "high" = too much for someone on the tower → come down now; "ground" = ground control decides.
   *  High only for a dangerous hazard seen with confidence ≥ 0.8. */
  function risk(a) {
    return a && ["ice", "lightning", "wind"].includes(a.hazard) && a.confidence >= 0.8 ? "high" : "ground";
  }

  function label(hazard, lang) {
    const l = LABEL[hazard] || LABEL.other;
    return l[lang] || l.en;
  }

  /** Does the forecast at this moment back the photo? w = {temperature °C, humidity %, blade_ice kg/m², …} (nulls allowed).
   *  Returns a short text with the values, or "" when the forecast does not back it. Only facts from the forecast. */
  function forecastCheck(hazard, w, lang) {
    if (!w || hazard !== "ice") return "";
    const T = w.temperature, H = w.humidity, I = w.blade_ice;
    const parts = [];
    if (I != null && I > 0) parts.push(`${{ en: "blade ice", es: "hielo en pala", de: "Blatteis" }[lang] || "blade ice"} ${I} kg/m²`);
    if (T != null && T <= 0) parts.push(`${T} °C`);
    if (H != null && H >= 90 && parts.length) parts.push(`${{ en: "humidity", es: "humedad", de: "Feuchte" }[lang] || "humidity"} ${H} %`);
    if (!parts.length) return "";
    return `${{ en: "backed by the forecast", es: "confirmado por la previsión", de: "von der Prognose bestätigt" }[lang] || "backed by the forecast"}: ${parts.join(", ")}`;
  }

  /** Browser only: shrink a camera photo to a JPEG data URL (longest side ≤ max px) so it fits the event limit. */
  function shrink(file, max = 800, quality = 0.7) {
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => {
        const s = Math.min(1, max / Math.max(img.width, img.height)), c = document.createElement("canvas");
        c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        resolve(c.toDataURL("image/jpeg", quality));
      };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("not an image")); };
      img.src = url;
    });
  }

  return { analyzePhoto, risk, label, forecastCheck, shrink, LABEL };
});
