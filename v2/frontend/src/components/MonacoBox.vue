<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { applyMonacoTheme, baseEditorOptions, loadMonaco } from '../utils/monacoLoader'

const props = defineProps({
  modelValue: { type: String, default: '' },
  language: { type: String, default: 'comware' },
  readOnly: { type: Boolean, default: true },
  dark: { type: Boolean, default: true },
  lineNumbers: { type: Boolean, default: true },
  wordWrap: { type: Boolean, default: false },
  minimap: { type: Boolean, default: true },
})

const emit = defineEmits(['update:modelValue', 'ready', 'save'])
const host = ref(null)
let editor = null
let model = null
let monaco = null
let suppress = false

onMounted(async () => {
  monaco = await loadMonaco()
  if (!host.value) return
  applyMonacoTheme(props.dark)
  model = monaco.editor.createModel(props.modelValue, props.language)
  editor = monaco.editor.create(host.value, {
    ...baseEditorOptions(props.dark),
    model,
    readOnly: props.readOnly,
    lineNumbers: props.lineNumbers ? 'on' : 'off',
    minimap: { ...baseEditorOptions(props.dark).minimap, enabled: props.minimap },
    wordWrap: props.wordWrap ? 'on' : 'off',
    tabSize: props.language === 'python' ? 4 : 2,
  })
  editor.onDidChangeModelContent(() => {
    if (suppress) return
    emit('update:modelValue', editor.getValue())
  })
  // Ctrl+S 交给页面处理（保存到磁盘），浏览器默认另存为在这里没有意义
  editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
    if (!props.readOnly) emit('save', editor.getValue())
  })
  emit('ready', editor)
})

watch(
  () => props.modelValue,
  (v) => {
    if (editor && v !== editor.getValue()) {
      suppress = true
      editor.setValue(v || '')
      suppress = false
    }
  },
)
watch(() => props.dark, (v) => applyMonacoTheme(v))
watch(
  () => props.minimap,
  (v) => {
    if (editor) editor.updateOptions({ minimap: { enabled: v } })
  },
)
watch(
  () => props.readOnly,
  (v) => {
    if (editor) editor.updateOptions({ readOnly: v })
  },
)
watch(
  () => props.language,
  (v) => {
    if (model && monaco) monaco.editor.setModelLanguage(model, v)
  },
)

onBeforeUnmount(() => {
  if (editor) editor.dispose()
  if (model) model.dispose()
  editor = null
  model = null
})
</script>

<template>
  <div ref="host" class="monaco-host" />
</template>

<style scoped>
.monaco-host {
  width: 100%;
  height: 100%;
  min-height: 0;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--line);
  background: var(--bg-soft);
}
</style>
