<script setup>
import { computed } from 'vue'

// 通用数据表格：列宽由 columns[].width 指定（CSS Grid），支持空态 / 行选择 / 粘性表头。
// 行类名统一用 dg- prefix，避免各页原来 .dev-row 列宽互相覆盖的问题。
const props = defineProps({
  columns: { type: Array, required: true },
  rows: { type: Array, default: () => [] },
  rowKey: { type: [String, Function], default: '' },
  selectable: { type: Boolean, default: false },
  selected: { type: Set, default: () => new Set() },
  empty: { type: String, default: '暂无数据' },
  rowClass: { type: Function, default: null },
  checkWidth: { type: String, default: '36px' },
  minWidth: { type: String, default: '' },
  fill: { type: Boolean, default: false },
})
const emit = defineEmits(['update:selected', 'row-click', 'row-dblclick'])

const gridStyle = computed(() => {
  const cols = props.columns.map((c) => c.width || 'minmax(0, 1fr)')
  if (props.selectable) cols.unshift(props.checkWidth)
  const style = { gridTemplateColumns: cols.join(' ') }
  if (props.minWidth) style.minWidth = props.minWidth
  return style
})

function keyOf(row, index) {
  if (typeof props.rowKey === 'function') return props.rowKey(row)
  if (props.rowKey) return row[props.rowKey]
  return index
}
function isChecked(row, index) {
  return props.selected.has(keyOf(row, index))
}
const allChecked = computed(() => props.rows.length > 0 && props.rows.every((r, i) => isChecked(r, i)))
const someChecked = computed(() => props.rows.some((r, i) => isChecked(r, i)))

function toggleAll() {
  const next = new Set(props.selected)
  if (allChecked.value) props.rows.forEach((r, i) => next.delete(keyOf(r, i)))
  else props.rows.forEach((r, i) => next.add(keyOf(r, i)))
  emit('update:selected', next)
}
function toggleOne(row, index) {
  const key = keyOf(row, index)
  const next = new Set(props.selected)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  emit('update:selected', next)
}
</script>

<template>
  <div class="dg-wrap" :class="{ fill }">
    <div class="dg-scroll">
      <div class="dg-head" :style="gridStyle">
        <span v-if="selectable" class="dg-chk">
          <input type="checkbox" :checked="allChecked" :indeterminate.prop="someChecked && !allChecked" @change="toggleAll" />
        </span>
        <span v-for="c in columns" :key="c.key" class="dg-cell" :class="c.class">{{ c.label }}</span>
      </div>
      <div v-if="!rows.length" class="pf-empty">{{ empty }}</div>
      <div
        v-for="(row, i) in rows"
        :key="keyOf(row, i)"
        class="dg-row"
        :class="[rowClass ? rowClass(row) : '', { checked: isChecked(row, i) }]"
        :style="gridStyle"
        @click="$emit('row-click', row)"
        @dblclick="$emit('row-dblclick', row)"
      >
        <span v-if="selectable" class="dg-chk" @click.stop>
          <input type="checkbox" :checked="isChecked(row, i)" @change="toggleOne(row, i)" />
        </span>
        <span v-for="c in columns" :key="c.key" class="dg-cell" :class="c.class">
          <slot :name="`cell-${c.key}`" :row="row" :index="i" :value="row[c.key]">{{ row[c.key] }}</slot>
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dg-wrap {
  border: 1px solid var(--line-soft);
  border-radius: 10px;
  overflow: hidden;
  min-width: 0;
}
/* 填满父容器模式：表格内部滚动，表头保持 sticky（下发监控的分栏视图用） */
.dg-wrap.fill {
  height: 100%;
  display: flex;
  flex-direction: column;
  border: 0;
  border-radius: 0;
}
.dg-wrap.fill .dg-scroll {
  flex: 1;
  min-height: 0;
}
.dg-scroll {
  overflow: auto;
}
.dg-head,
.dg-row {
  display: grid;
  gap: 10px;
  align-items: center;
  padding: 7px 12px;
  border-bottom: 1px dashed var(--line-soft);
  font-size: 12px;
}
.dg-head {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--elev-2);
  color: var(--text-faint);
  font-size: 11px;
  border-bottom: 1px solid var(--line);
}
.dg-row:last-child {
  border-bottom: 0;
}
.dg-row:hover {
  background: var(--elev-2);
}
.dg-row.checked {
  background: var(--brand-soft);
}
.dg-row.checked:hover {
  background: var(--brand-soft);
}
.dg-chk {
  display: flex;
  align-items: center;
}
.dg-cell {
  min-width: 0;
}
.dg-cell.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
