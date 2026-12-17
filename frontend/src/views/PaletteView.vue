<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, watch } from "vue";
import { APP_STATE_KEY } from "../composables/appStateKey";
import {
  PALETTE_DEFAULT_HEX,
  PALETTE_SWATCHES,
  hexToHsv,
  hsvToHex,
  isHex,
} from "../lib/paletteColor";

const app = inject(APP_STATE_KEY);
if (!app) {
  throw new Error("App state is not provided");
}
const { engine, connection, setPalette } = app;

const offline = computed(
  () => connection.value === "offline" || connection.value === "reconnecting",
);

// What the executor reports. A local pick shows at once and yields to the
// executor value when it matches, or after a few seconds.
const onHold = ref<boolean | null>(null);
const hexHold = ref<string | null>(null);
let holdTimer: number | null = null;

function armHoldTimer() {
  if (holdTimer !== null) window.clearTimeout(holdTimer);
  holdTimer = window.setTimeout(() => {
    onHold.value = null;
    hexHold.value = null;
    holdTimer = null;
  }, 4000);
}

const paletteOn = computed(() => onHold.value ?? Boolean(engine.value?.palette_on));
const currentHex = computed(() => {
  const held = hexHold.value;
  if (held && isHex(held)) return held.toLowerCase();
  const live = engine.value?.palette_hex;
  return live && isHex(live) ? live.toLowerCase() : PALETTE_DEFAULT_HEX;
});

watch(
  () => engine.value?.palette_on,
  (value) => {
    if (onHold.value !== null && value === onHold.value) onHold.value = null;
  },
);
watch(
  () => engine.value?.palette_hex,
  (value) => {
    if (hexHold.value !== null && value?.toLowerCase() === hexHold.value) hexHold.value = null;
  },
);

function send(patch: { enabled?: boolean; color?: string }) {
  armHoldTimer();
  void Promise.resolve(setPalette(patch)).catch(() => {
    onHold.value = null;
    hexHold.value = null;
  });
}

function toggle() {
  const next = !paletteOn.value;
  onHold.value = next;
  send({ enabled: next });
}

function pickColor(hex: string) {
  hexHold.value = hex;
  send({ color: hex });
}

// --- free colour strips ------------------------------------------------------

const hsv = computed(() => hexToHsv(currentHex.value));
// Hue is kept apart: grey and white have no hue of their own to show.
const hueKeep = ref(hsv.value.h);
watch(hsv, (value) => {
  if (value.s > 0.02) hueKeep.value = value.h;
});
const hue = computed(() => (hsv.value.s > 0.02 ? hsv.value.h : hueKeep.value));
const sat = computed(() => hsv.value.s);

const hueMarkerLeft = computed(() => `${(hue.value / 360) * 100}%`);
const satMarkerLeft = computed(() => `${sat.value * 100}%`);
const satGradient = computed(
  () => `linear-gradient(90deg, #ffffff, ${hsvToHex(hue.value, 1)})`,
);

let lastSent = 0;
let trailing: number | null = null;
function sendThrottled(hex: string) {
  hexHold.value = hex;
  const now = Date.now();
  if (trailing !== null) window.clearTimeout(trailing);
  if (now - lastSent >= 90) {
    lastSent = now;
    send({ color: hex });
    return;
  }
  trailing = window.setTimeout(() => {
    trailing = null;
    lastSent = Date.now();
    send({ color: hex });
  }, 90);
}

function fraction(event: PointerEvent, el: HTMLElement): number {
  const rect = el.getBoundingClientRect();
  if (rect.width <= 0) return 0;
  return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
}

function stripDown(kind: "hue" | "sat", event: PointerEvent) {
  const el = event.currentTarget as HTMLElement;
  el.setPointerCapture(event.pointerId);
  stripMove(kind, event);
}

function stripMove(kind: "hue" | "sat", event: PointerEvent) {
  const el = event.currentTarget as HTMLElement;
  if (event.type === "pointermove" && !el.hasPointerCapture(event.pointerId)) return;
  const f = fraction(event, el);
  if (kind === "hue") {
    const h = f * 360;
    hueKeep.value = h;
    sendThrottled(hsvToHex(h, Math.max(sat.value, 0.05)));
  } else {
    sendThrottled(hsvToHex(hue.value, f));
  }
}

function stripKey(kind: "hue" | "sat", event: KeyboardEvent) {
  const step = event.shiftKey ? 0.1 : 0.02;
  let delta = 0;
  if (event.key === "ArrowRight" || event.key === "ArrowUp") delta = step;
  else if (event.key === "ArrowLeft" || event.key === "ArrowDown") delta = -step;
  else return;
  event.preventDefault();
  if (kind === "hue") {
    const h = (hue.value / 360 + delta + 1) % 1;
    hueKeep.value = h * 360;
    sendThrottled(hsvToHex(h * 360, Math.max(sat.value, 0.05)));
  } else {
    sendThrottled(hsvToHex(hue.value, Math.min(1, Math.max(0, sat.value + delta))));
  }
}

onBeforeUnmount(() => {
  if (holdTimer !== null) window.clearTimeout(holdTimer);
  if (trailing !== null) window.clearTimeout(trailing);
});
</script>

<template>
  <section
    class="palette"
    :class="{ 'is-off': offline }"
  >
    <div class="palette__bar">
      <label class="palette__switch">
        <span>Палитра</span>
        <button
          type="button"
          class="theme-slider"
          :class="{ 'is-dark': paletteOn }"
          role="switch"
          :aria-checked="paletteOn"
          aria-label="Режим палитры"
          :disabled="offline"
          @click="toggle"
        >
          <span class="theme-slider__thumb" />
        </button>
      </label>
      <p class="palette__hint">
        {{
          paletteOn
            ? "Весь свет текущего пресета окрашен в выбранный цвет."
            : "Выключено: пресет светит своими цветами."
        }}
      </p>
    </div>

    <div
      class="palette__swatches"
      role="listbox"
      aria-label="Готовые цвета"
    >
      <button
        v-for="item in PALETTE_SWATCHES"
        :key="item.id"
        type="button"
        class="palette__swatch"
        :class="{ 'is-on': currentHex === item.hex }"
        role="option"
        :aria-selected="currentHex === item.hex"
        :aria-label="item.label"
        :title="item.label"
        :style="{ background: item.hex }"
        :disabled="offline"
        @click="pickColor(item.hex)"
      />
    </div>

    <div class="palette__free">
      <span class="palette__caption">Любой цвет</span>
      <div
        class="palette__strip palette__strip--hue"
        role="slider"
        tabindex="0"
        aria-label="Оттенок"
        aria-valuemin="0"
        aria-valuemax="360"
        :aria-valuenow="Math.round(hue)"
        @pointerdown="stripDown('hue', $event)"
        @pointermove="stripMove('hue', $event)"
        @keydown="stripKey('hue', $event)"
      >
        <span
          class="palette__marker"
          :style="{ left: hueMarkerLeft }"
        />
      </div>
      <div
        class="palette__strip"
        role="slider"
        tabindex="0"
        aria-label="Насыщенность"
        aria-valuemin="0"
        aria-valuemax="100"
        :aria-valuenow="Math.round(sat * 100)"
        :style="{ background: satGradient }"
        @pointerdown="stripDown('sat', $event)"
        @pointermove="stripMove('sat', $event)"
        @keydown="stripKey('sat', $event)"
      >
        <span
          class="palette__marker"
          :style="{ left: satMarkerLeft }"
        />
      </div>
      <div class="palette__current">
        <span
          class="palette__chip"
          :style="{ background: currentHex }"
        />
        <code>{{ currentHex }}</code>
      </div>
    </div>
  </section>
</template>

<style scoped>
.palette {
  display: flex;
  flex-direction: column;
  gap: var(--s-5);
  max-width: 720px;
}
.palette.is-off {
  opacity: 0.55;
}
.palette__bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--s-3) var(--s-5);
}
.palette__switch {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 15px;
}
.palette__hint {
  margin: 0;
  color: var(--text-dim);
  font-size: 14px;
}
.palette__swatches {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: var(--s-3);
}
.palette__swatch {
  aspect-ratio: 1.3;
  min-height: var(--control-h);
  border: 2px solid var(--line-strong);
  border-radius: var(--r-md);
  padding: 0;
  cursor: pointer;
}
.palette__swatch.is-on {
  border-color: var(--text);
  box-shadow: 0 0 0 2px var(--bg-0);
  outline: 2px solid var(--text);
  outline-offset: 1px;
}
.palette__swatch:disabled {
  cursor: not-allowed;
}
.palette__free {
  display: flex;
  flex-direction: column;
  gap: var(--s-3);
}
.palette__caption {
  color: var(--text-dim);
  font-size: 14px;
}
.palette__strip {
  position: relative;
  height: 40px;
  border: 1px solid var(--line-strong);
  border-radius: var(--r-md);
  touch-action: none;
  cursor: pointer;
}
.palette__strip--hue {
  background: linear-gradient(
    90deg,
    #ff0000 0%,
    #ffff00 16.67%,
    #00ff00 33.33%,
    #00ffff 50%,
    #0000ff 66.67%,
    #ff00ff 83.33%,
    #ff0000 100%
  );
}
.palette__strip:focus-visible {
  outline: 2px solid var(--orng);
  outline-offset: 2px;
}
.palette__marker {
  position: absolute;
  top: -4px;
  bottom: -4px;
  width: 6px;
  margin-left: -3px;
  border-radius: 3px;
  background: #fff;
  box-shadow: 0 0 0 2px #000;
  pointer-events: none;
}
.palette__current {
  display: flex;
  align-items: center;
  gap: var(--s-3);
  color: var(--text-dim);
  font-family: var(--mono);
  font-size: 13px;
}
.palette__chip {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 1px solid var(--line-strong);
}
@media (max-width: 480px) {
  .palette__swatches {
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: var(--s-2);
  }
}
</style>
