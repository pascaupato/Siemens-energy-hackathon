/* The "on the tower" countdown: time left until the job's planned end, as the Check screen's tower panel shows it.
     Tower.left(ms, lang) -> { text, level }
       ms > 15 min   "1 h 12 min left"   level "ok"
       0..15 min     "12 min left"       level "warn"   (amber)
       < 0           "5 min over"        level "over"   (red)
   Minutes are rounded up while time is left (30 s left is "1 min left", never "0 min"), down once it is over. */
(function (root) {
  const W = {
    en: { left: "{d} left", over: "{d} over time" },
    es: { left: "Quedan {d}", over: "{d} pasado de hora" },
    de: { left: "Noch {d}", over: "{d} überzogen" },
  };
  const dur = (m) => {
    const h = Math.floor(m / 60), mm = m % 60;
    return h ? (mm ? `${h} h ${mm} min` : `${h} h`) : `${mm} min`;
  };
  const T = {
    WARN_MS: 15 * 60000,
    dur,
    left(ms, lang) {
      const w = W[lang] || W.en;
      if (ms >= 0) {
        const m = Math.ceil(ms / 60000);
        return { text: w.left.replace("{d}", dur(m)), level: ms <= T.WARN_MS ? "warn" : "ok" };
      }
      const m = Math.max(1, Math.floor(-ms / 60000));
      return { text: w.over.replace("{d}", dur(m)), level: "over" };
    },
  };
  root.Tower = T;
  if (typeof module !== "undefined") module.exports = T;
})(typeof window !== "undefined" ? window : globalThis);
