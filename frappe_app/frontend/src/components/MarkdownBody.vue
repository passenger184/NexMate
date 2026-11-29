<script setup lang="ts">
import { computed, useTemplateRef } from "vue";
import { renderMarkdown } from "../lib/markdown";

const props = defineProps<{ source: string }>();
const root = useTemplateRef<HTMLElement>("root");
const html = computed(() => renderMarkdown(props.source));

function copyText(text: string, button: HTMLButtonElement): void {
  const done = (): void => {
    button.textContent = "Copied";
    setTimeout(() => {
      button.textContent = "Copy";
    }, 1200);
  };
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).then(done, done);
  } else {
    done();
  }
}

function onClick(event: MouseEvent): void {
  const target = event.target as HTMLElement | null;
  const button = target?.closest<HTMLButtonElement>(".cp-copy");
  if (!button) return;
  const pre = button.dataset.target
    ? root.value?.querySelector<HTMLElement>(`#${button.dataset.target}`)
    : null;
  copyText(pre?.textContent || "", button);
}
</script>

<template>
  <!-- The single audited raw-HTML boundary. renderMarkdown escapes first. -->
  <div ref="root" class="cp-answer" @click="onClick" v-html="html" />
</template>
