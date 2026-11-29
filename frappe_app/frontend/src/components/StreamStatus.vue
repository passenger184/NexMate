<script setup lang="ts">
import { computed } from "vue";
import { errorText } from "../lib/provider";

const props = defineProps<{ code: string | null }>();
const emit = defineEmits<{ retry: [] }>();
const note = computed(() => errorText(props.code));
</script>

<template>
  <div class="cp-interrupted">
    <div class="cp-interrupted-note">{{ note }}</div>
    <button class="cp-settings-action" type="button" @click="emit('retry')">
      Retry
    </button>
  </div>
</template>
