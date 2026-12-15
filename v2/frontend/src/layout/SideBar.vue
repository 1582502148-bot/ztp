<script setup>
import { groups } from '../router'
import { useAppStore } from '../stores/app'
import Icon from '../components/Icon.vue'

const app = useAppStore()
</script>

<template>
  <aside class="sidebar" :class="{ collapsed: app.collapsed }">
    <div class="brand" :title="`ZTP 部署工具 v${app.info?.version || '1.0.2'}`">
      <div class="brand-mark">Z</div>
      <div v-if="!app.collapsed" class="brand-text">
        <div class="brand-name">ZTP 部署工具</div>
        <div class="brand-tag">v{{ app.info?.version || '1.0.2' }}</div>
      </div>
    </div>

    <nav class="nav">
      <template v-for="g in groups" :key="g.title">
        <div class="nav-group">{{ g.title }}</div>
        <button
          v-for="r in g.routes"
          :key="r.path"
          class="nav-item"
          :class="{ active: app.route === r.path }"
          type="button"
          :title="r.title"
          @click="app.go(r.path)"
        >
          <Icon :name="r.icon" :size="16" />
          <span class="nav-label">{{ r.title }}</span>
        </button>
      </template>
    </nav>

    <div class="side-foot">
      <button
        class="icon-btn"
        type="button"
        :title="app.collapsed ? '展开侧栏' : '折叠侧栏'"
        @click="app.toggleSidebar()"
      >
        <Icon :name="app.collapsed ? 'chevron-right' : 'chevron-left'" :size="16" />
      </button>
      <span v-if="!app.collapsed" class="faint small" style="margin-left: auto">
        {{ app.info?.primary_ip || '' }}
      </span>
    </div>
  </aside>
</template>
