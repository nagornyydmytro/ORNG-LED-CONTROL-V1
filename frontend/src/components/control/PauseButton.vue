<script setup lang="ts">
defineProps<{
  active: boolean;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  toggle: [];
}>();
</script>

<template>
  <button
    type="button"
    class="pause-btn"
    :class="{ active }"
    :aria-pressed="active"
    :aria-label="active ? 'Продовжити' : 'Пауза'"
    :title="active ? 'Продовжити' : 'Пауза'"
    :disabled="disabled"
    @click="emit('toggle')"
  >
    <svg
      v-if="!active"
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <rect
        x="6"
        y="5"
        width="4"
        height="14"
        rx="1"
        fill="currentColor"
      />
      <rect
        x="14"
        y="5"
        width="4"
        height="14"
        rx="1"
        fill="currentColor"
      />
    </svg>
    <svg
      v-else
      viewBox="0 0 24 24"
      aria-hidden="true"
    >
      <path
        d="M8 5v14l11-7z"
        fill="currentColor"
      />
    </svg>
  </button>
</template>
