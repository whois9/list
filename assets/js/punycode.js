/**
 * RFC 3492 punycode encoding (Unicode label → ASCII "xn--…" form).
 * Encoding direction only — that's all an RDAP client needs.
 * Adapted from the reference algorithm in RFC 3492.
 */

const BASE = 36, TMIN = 1, TMAX = 26, SKEW = 38, DAMP = 700,
      INITIAL_BIAS = 72, INITIAL_N = 128;

function adapt(delta, numPoints, firstTime) {
  delta = firstTime ? Math.floor(delta / DAMP) : delta >> 1;
  delta += Math.floor(delta / numPoints);
  let k = 0;
  while (delta > ((BASE - TMIN) * TMAX) >> 1) {
    delta = Math.floor(delta / (BASE - TMIN));
    k += BASE;
  }
  return k + Math.floor((BASE - TMIN + 1) * delta / (delta + SKEW));
}

/** RFC 3492 digit: 0..25 → 'a'..'z', 26..35 → '0'..'9'. */
function digitChar(d) {
  return String.fromCharCode(d < 26 ? 97 + d : 48 + d - 26);
}

/** Encode one Unicode string label into its punycode ASCII form (no xn-- prefix). */
export function encodeLabel(input) {
  const inputCodes = [];
  for (const ch of input) inputCodes.push(ch.codePointAt(0));
  let n = INITIAL_N;
  let delta = 0, bias = INITIAL_BIAS;
  const basic = inputCodes.filter(c => c < n);
  let h = basic.length;
  let output = basic.map(c => String.fromCharCode(c)).join("");
  const total = inputCodes.length;
  if (h === total) return output; // pure-basic label
  if (basic.length > 0) output += "-";

  while (h < total) {
    let m = Number.MAX_SAFE_INTEGER;
    for (const c of inputCodes) if (c >= n && c < m) m = c;
    delta += (m - n) * (h + 1);
    n = m;
    for (const c of inputCodes) {
      if (c < n) { delta++; continue; }
      if (c === n) {
        let q = delta;
        let t = TMIN;
        for (let k = BASE; ; k += BASE) {
          t = k <= bias ? TMIN : k >= bias + TMAX ? TMAX : k - bias;
          if (q < t) break;
          output += digitChar(t + ((q - t) % (BASE - t)));
          q = Math.floor((q - t) / (BASE - t));
        }
        output += digitChar(q); // remainder digit (q < t)
        bias = adapt(delta, h + 1, h === basic.length);
        delta = 0;
        h++;
      }
    }
    delta++;
    n++;
  }
  return output;
}

/**
 * Convert a full domain name to its ASCII (punycode) form.
 * Non-ASCII labels become "xn--…"; ASCII labels are lowercased and kept.
 */
export function toAsciiDomain(name) {
  return name.split(".").map(label => {
    if (!label) return label;
    // eslint-disable-next-line no-control-regex
    if (!/[^\u0000-\u007f]/.test(label)) return label.toLowerCase();
    return "xn--" + encodeLabel(label.toLowerCase());
  }).join(".");
}
