<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ diff: string }>();

const lines = computed(() =>
  String(props.diff || "")
    .split("\n")
    .map((line) => {
      let cls = "";
      let mark = " ";
      if (/^\+\+\+|^---|^diff /.test(line)) cls = "cp-diff-file";
      else if (line.startsWith("@@")) cls = "cp-diff-hunk";
      else if (line.startsWith("+")) {
        cls = "cp-diff-add";
        mark = "+";
      } else if (line.startsWith("-")) {
        cls = "cp-diff-del";
        mark = "-";
      }
      return { line: line || " ", cls, mark };
    }),
);
</script>

<template>
  <div class="cp-diff">
    <div
      v-for="(row, index) in lines"
      :key="index"
      class="cp-diff-line"
      :class="row.cls"
    >
      <span class="cp-gutter">{{ row.mark }}</span><span>{{ row.line }}</span>
    </div>
  </div>
</template>
