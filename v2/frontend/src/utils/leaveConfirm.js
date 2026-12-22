import { h, ref } from 'vue'
import { NButton } from 'naive-ui'

// 有未保存改动时的统一确认框：返回 true 表示可以离开当前页。
// save 省略时只给「取消 / 不保存离开」（例如改动无法自动落盘的情况）。
export function confirmUnsaved({ dialog, title, content, save }) {
  return new Promise((resolve) => {
    let settled = false
    let dlg = null
    const busy = ref(false)
    const finish = (ok) => {
      if (settled) return
      settled = true
      if (dlg) dlg.destroy()
      resolve(ok)
    }
    const actions = () => {
      const buttons = [
        h(NButton, { size: 'small', quaternary: true, onClick: () => finish(false) }, () => '取消'),
        h(NButton, { size: 'small', secondary: true, onClick: () => finish(true) }, () => '不保存，直接离开'),
      ]
      if (save) {
        buttons.push(h(NButton, {
          size: 'small',
          type: 'primary',
          loading: busy.value,
          onClick: async () => {
            if (busy.value) return
            busy.value = true
            try {
              if (await save()) finish(true)
            } finally {
              busy.value = false
            }
          },
        }, () => '保存并离开'))
      }
      return h('div', { class: 'leave-actions' }, buttons)
    }
    dlg = dialog.warning({
      title,
      content,
      maskClosable: false,
      closeOnEsc: false,
      action: actions,
      onClose: () => finish(false),
    })
  })
}
