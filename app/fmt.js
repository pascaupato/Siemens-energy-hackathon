/* Shared text formatter for numbers, units and comparison operators. cards.js, the Details view and the chat use it.
   It takes PLAIN text, never HTML. It splits the text into tokens and escapes each one:
     "5.9 m/s"   -> <span class="vnum">5.9</span><span class="unit"> m/s</span>   (the unit is grey, the number is unchanged)
     "08:00 UTC" -> <span class="vnum">08:00</span><span class="unit"> UTC</span>
     "<=" / "≤"  -> <span class="op"><=</span>   JetBrains Mono with ligatures draws it as ≤. If that font
                    did not load, the span holds the Unicode ≤ ≥ ≠ instead.
   The data, the model text and the tests keep the ASCII operators. Only the HTML changes. */
(function (root) {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const UNI = { "<=": "≤", ">=": "≥", "!=": "≠", "<": "<", ">": ">" }, ASCII = { "≤": "<=", "≥": ">=", "≠": "!=" };
  const UNITS = ["m/s", "km/h", "mm/h", "kg/m²", "kg/m2", "°C", "%", "min", "h", "UTC"];
  const U = UNITS.map((u) => u.replace(/[/.*+?^${}()|[\]\\]/g, "\\$&")).join("|");
  // a time with UTC | a number with a unit | an operator
  const TOK = new RegExp(`(\\d{1,2}:\\d{2})(\\s?)(UTC)(?![\\p{L}\\d])|(-?\\d+(?:[.,]\\d+)*)(\\s?)(${U})(?![\\p{L}\\d/²])|(<=|>=|!=|≤|≥|≠|<|>)`, "gu");
  const F = {
    lig: true,                                   // false once the font is known to be missing
    op(o) { const a = ASCII[o] || o; return `<span class="op">${esc(F.lig ? a : UNI[a] || a)}</span>`; },
    unit(u, space = true) { return u ? `<span class="unit">${esc((space ? " " : "") + u)}</span>` : ""; },
    val(n, u) { return `<span class="vnum">${esc(n)}</span>` + F.unit(u); },
    text(s) {
      s = String(s ?? "");
      let out = "", last = 0;
      for (const m of s.matchAll(TOK)) {
        out += esc(s.slice(last, m.index));
        if (m[1]) out += `<span class="vnum">${esc(m[1])}</span><span class="unit">${esc(m[2] + m[3])}</span>`;
        else if (m[4]) out += `<span class="vnum">${esc(m[4])}</span><span class="unit">${esc(m[5] + m[6])}</span>`;
        else out += F.op(m[7]);
        last = m.index + m[0].length;
      }
      return out + esc(s.slice(last));
    },
    onchange: null,
  };
  // if the font fails to load, switch to Unicode operators and render again
  if (root.document && document.fonts && document.fonts.load) {
    document.fonts.load('400 1em "JetBrains Mono"', "<=").then((f) => { if (!f.length) { F.lig = false; F.onchange && F.onchange(); } })
      .catch(() => { F.lig = false; F.onchange && F.onchange(); });
  }
  root.Fmt = F;
  if (typeof module !== "undefined") module.exports = F;
})(typeof window !== "undefined" ? window : globalThis);
