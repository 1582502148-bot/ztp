<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { applyMonacoTheme, baseEditorOptions, loadMonaco } from '../utils/monacoLoader'

const props = defineProps({
  original: { type: String, default: '' },
  modified: { type: String, default: '' },
  language: { type: String, default: 'comware' },
  dark: { type: Boolean, default: true },
  // true = 双栏对照；false = 内联（一行内红绿标注）
  sideBySide: { type: Boolean, default: true },
})

const host = ref(null)
let diffEditor = null
let monaco = null

async function build() {
  monaco = await loadMonaco()
  if (!host.value) return
  const options = {
    ...baseEditorOptions(props.dark),
    readOnly: true,
    originalEditable: false,
    renderSideBySide: props.sideBySide,
    renderOverviewRuler: false,
    minimap: { enabled: false },
    fontSize: 12,
  }
  if (!diffEditor) {
    diffEditor = monaco.editor.createDiffEditor(host.value, options)
  } else {
    diffEditor.updateOptions(options)
  }
  applyMonacoTheme(props.dark)
  const previous = diffEditor.getModel()
  diffEditor.setModel({
    original: monaco.editor.createModel(props.original || '', props.language),
    modified: monaco.editor.createModel(props.modified || '', props.language),
  })
  if (previous) {
    previous.original.dispose()
    previous.modified.dispose()
  }
}

watch(() => [props.original, props.modified, props.dark, props.sideBySide], build)
onMounted(build)
onBeforeUnmount(() => {
  if (diffEditor) {
    const models = diffEditor.getModel()
    if (models) {
      models.original.dispose()
      models.modified.dispose()
    }
    diffEditor.dispose()
    diffEditor = null
  }
})
</script>

<template>
  <div ref="host" class="diff-host" />
</template>

<style scoped>
.diff-host {
  width: 100%;
  height: 100%;
  min-height: 320px;
}
</style>
