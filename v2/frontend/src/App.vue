<script setup>
import { computed } from 'vue'
import {
  NConfigProvider,
  NDialogProvider,
  NMessageProvider,
  darkTheme,
  dateZhCN,
  zhCN,
} from 'naive-ui'
import AppShell from './layout/AppShell.vue'
import { useAppStore } from './stores/app'

const app = useAppStore()
const theme = computed(() => (app.dark ? darkTheme : null))

const themeOverrides = computed(() => ({
  common: {
    primaryColor: '#4d8dff',
    primaryColorHover: '#6ea3ff',
    primaryColorPressed: '#3d79e6',
    primaryColorSuppl: '#4d8dff',
    borderRadius: '9px',
    fontFamily: "'Inter','Segoe UI',system-ui,-apple-system,'Microsoft YaHei',sans-serif",
  },
  Card: { borderRadius: '14px' },
  Button: { fontWeight: '500' },
  Tag: { borderRadius: '6px' },
}))
</script>

<template>
  <n-config-provider
    :theme="theme"
    :theme-overrides="themeOverrides"
    :locale="zhCN"
    :date-locale="dateZhCN"
  >
    <n-message-provider :max="3">
      <n-dialog-provider>
        <AppShell />
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>
