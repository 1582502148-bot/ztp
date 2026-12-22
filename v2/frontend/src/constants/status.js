// 设备状态：顺序与后端 state.STATUS_ORDER 保持一致（设备表排序、监控筛选都按它）
export const STATUS_ORDER = ['待开局', '已拉取配置', '升级中', '已下发配置', '传输失败']

// naive-ui 标签配色
export const STATUS_TYPE = {
  待开局: 'default',
  已拉取配置: 'info',
  升级中: 'warning',
  已下发配置: 'success',
  传输失败: 'error',
}

// 纯文字着色（与型号页一致的轻量风格）
export const STATUS_CLASS = {
  待开局: 'idle',
  已拉取配置: 'info',
  升级中: 'warn',
  已下发配置: 'ok',
  传输失败: 'err',
}
