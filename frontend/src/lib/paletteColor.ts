/** Palette mode colours. Everything here is plain #rrggbb. */

export const PALETTE_DEFAULT_HEX = "#ff6b00";

export const PALETTE_SWATCHES = [
  { id: "red", label: "Красный", hex: "#ff1a1a" },
  { id: "orange", label: "Оранжевый", hex: "#ff6b00" },
  { id: "yellow", label: "Жёлтый", hex: "#ffd400" },
  { id: "lime", label: "Лайм", hex: "#a6ff00" },
  { id: "green", label: "Зелёный", hex: "#1eff2e" },
  { id: "cyan", label: "Бирюзовый", hex: "#00f2f2" },
  { id: "blue", label: "Синий", hex: "#1e47ff" },
  { id: "violet", label: "Фиолетовый", hex: "#b300ff" },
  { id: "pink", label: "Розовый", hex: "#ff2fa8" },
  { id: "white", label: "Белый", hex: "#ffffff" },
] as const;

export function isHex(value: unknown): value is string {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value);
}

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

/** h in degrees 0..360, s and v in 0..1. */
export function hsvToHex(h: number, s: number, v = 1): string {
  const hue = ((h % 360) + 360) % 360;
  const sat = clamp01(s);
  const val = clamp01(v);
  const c = val * sat;
  const x = c * (1 - Math.abs(((hue / 60) % 2) - 1));
  const m = val - c;
  let r = 0;
  let g = 0;
  let b = 0;
  if (hue < 60) [r, g, b] = [c, x, 0];
  else if (hue < 120) [r, g, b] = [x, c, 0];
  else if (hue < 180) [r, g, b] = [0, c, x];
  else if (hue < 240) [r, g, b] = [0, x, c];
  else if (hue < 300) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  const byte = (n: number) =>
    Math.round((n + m) * 255)
      .toString(16)
      .padStart(2, "0");
  return `#${byte(r)}${byte(g)}${byte(b)}`;
}

export function hexToHsv(hex: string): { h: number; s: number; v: number } {
  const text = isHex(hex) ? hex : PALETTE_DEFAULT_HEX;
  const r = parseInt(text.slice(1, 3), 16) / 255;
  const g = parseInt(text.slice(3, 5), 16) / 255;
  const b = parseInt(text.slice(5, 7), 16) / 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const d = max - min;
  let h = 0;
  if (d > 0) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
    if (h < 0) h += 360;
  }
  return { h, s: max === 0 ? 0 : d / max, v: max };
}
