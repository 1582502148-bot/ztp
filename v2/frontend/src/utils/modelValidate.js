// 型号条目的前端即时校验（与后端 validate_model 同口径，权威判定仍在后端）
export function validateModel(name, info) {
  const errors = []
  const warnings = []
  const trimmed = (name || '').trim()
  if (!trimmed) errors.push('型号名称不能为空')
  else if (/[\\/:*?"<>|]/.test(trimmed)) errors.push('型号名称不能含特殊字符')

  const up = (info.upgrade_command || '').trim()
  if (!up) warnings.push('升级命令为空，该型号暂不能用于生成升级脚本')
  else if (!up.includes('{ipe}')) errors.push('升级命令必须包含 {ipe} 占位符')

  const upp = (info.upgrade_with_patch_command || '').trim()
  if (upp && (!upp.includes('{ipe}') || !upp.includes('{patch}'))) {
    errors.push('升级+补丁命令必须同时包含 {ipe} 与 {patch}')
  }
  const patch = (info.patch_command || '').trim()
  if (patch && !patch.includes('{patch}')) errors.push('补丁命令必须包含 {patch} 占位符')
  if ((info.default_patch || '').trim() && !patch) warnings.push('填了默认补丁但补丁命令为空')
  if (patch && !(info.default_patch || '').trim()) warnings.push('有补丁命令但默认补丁文件为空')

  for (const [key, label] of [['upgrade_command', '升级命令'], ['upgrade_with_patch_command', '升级+补丁命令'], ['patch_command', '补丁命令']]) {
    for (const ph of (info[key] || '').match(/\{[^{}]*\}/g) || []) {
      if (ph !== '{ipe}' && ph !== '{patch}') warnings.push(`${label}含未知占位符 ${ph}`)
    }
  }
  if (!(info.reboot_command || '').trim()) warnings.push('重启命令为空')
  return { errors, warnings }
}

// 把命令里的占位符替换成实际文件名，给用户看「烤进脚本后长什么样」
export function renderCommand(cmd, version, patch) {
  return (cmd || '')
    .replaceAll('{ipe}', version || '<版本文件>')
    .replaceAll('{patch}', patch || '<补丁文件>')
}
