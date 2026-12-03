/* One small face per demo user (inline SVG, no external files). The header, the user picker and Settings > Switch user
   use it:  Avatars.svg("ana", 28)  ->  "<svg …>…</svg>". An unknown id gets a neutral face. */
(function (root) {
  // bg: circle colour · skin · hair colour · hair: shape of the hair
  const P = {
    ana:     { bg: "#CFE8E8", skin: "#F2C9A5", hairC: "#6B3A1E", hair: "long" },
    ben:     { bg: "#D9E2F2", skin: "#8D5A3B", hairC: "#1E1A18", hair: "short" },
    carla:   { bg: "#F2DEDA", skin: "#E8B48F", hairC: "#C9792E", hair: "bun" },
    david:   { bg: "#E2EBD5", skin: "#C68C63", hairC: "#3B3B3B", hair: "beard" },
    manager: { bg: "#E8E4D2", skin: "#F0C3A0", hairC: "#555", hair: "helmet" },
  };
  const DEF = { bg: "#E3E6E8", skin: "#D9A988", hairC: "#4A4A4A", hair: "short" };
  const HAIR = {   // drawn in a 32×32 box; the face is a circle at (16,17) r 8
    long: (c) => `<path d="M7.5 18 C7 8 25 8 24.5 18 L25 27 L21.5 27 L22 17 C19 14 13 14 10 17 L10.5 27 L7 27 Z" fill="${c}"/>`,
    short: (c) => `<path d="M8 16 C8 8.5 24 8.5 24 16 C21 12.5 11 12.5 8 16 Z" fill="${c}"/>`,
    bun: (c) => `<circle cx="16" cy="6.5" r="3.2" fill="${c}"/><path d="M8 16.5 C8 8.5 24 8.5 24 16.5 C20 12 12 12 8 16.5 Z" fill="${c}"/>`,
    beard: (c) => `<path d="M8 15.5 C8 9 24 9 24 15.5 C21 12.5 11 12.5 8 15.5 Z" fill="${c}"/><path d="M9 18.5 C10 26 22 26 23 18.5 C21 22.5 11 22.5 9 18.5 Z" fill="${c}"/>`,
    helmet: () => `<path d="M7 15 C7 6.5 25 6.5 25 15 Z" fill="#F2B705"/><rect x="5.5" y="14.2" width="21" height="2.2" rx="1.1" fill="#D99E00"/>`,
  };
  const A = {
    ids: Object.keys(P),
    svg(id, size = 28) {
      const p = P[String(id || "").toLowerCase()] || DEF, beard = p.hair === "beard";
      return `<svg class="avatar" width="${size}" height="${size}" viewBox="0 0 32 32" aria-hidden="true">`
        + `<circle cx="16" cy="16" r="16" fill="${p.bg}"/>`
        + `<path d="M7 32 C7 25 25 25 25 32 Z" fill="${p.hairC === "#555" ? "#F28C28" : "#5B7A8C"}"/>`   // shoulders (manager: hi-vis)
        + `<circle cx="16" cy="17" r="8" fill="${p.skin}"/>`
        + HAIR[p.hair](p.hairC)
        + `<circle cx="13" cy="17.2" r="1" fill="#2A2A2A"/><circle cx="19" cy="17.2" r="1" fill="#2A2A2A"/>`
        + (beard ? "" : `<path d="M13.3 20.6 Q16 22.6 18.7 20.6" stroke="#2A2A2A" stroke-width="1.1" fill="none" stroke-linecap="round"/>`)
        + `</svg>`;
    },
  };
  root.Avatars = A;
  if (typeof module !== "undefined") module.exports = A;
})(typeof window !== "undefined" ? window : globalThis);
