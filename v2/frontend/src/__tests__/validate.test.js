import { describe, expect, it } from 'vitest'
import { isIPv4, validateDhcpForm } from '../utils/dhcpValidate'
import { renderCommand, validateModel } from '../utils/modelValidate'

const baseModel = {
  upgrade_command: 'boot-loader file flash:/{ipe} main',
  upgrade_with_patch_command: '',
  patch_command: '',
  reboot_command: 'reboot force',
  commit_command: 'install commit',
}

describe('validateModel', () => {
  it('名称与 {ipe} 占位符齐全时无错误', () => {
    const { errors } = validateModel('H3C S5560', baseModel)
    expect(errors).toEqual([])
  })

  it('缺名称或特殊字符报错', () => {
    expect(validateModel('', baseModel).errors).toContain('型号名称不能为空')
    expect(validateModel('a/b', baseModel).errors).toContain('型号名称不能含特殊字符')
  })

  it('升级命令缺占位符 / 补丁命令缺 {patch} 报错', () => {
    expect(validateModel('X', { ...baseModel, upgrade_command: 'boot-loader file x main' }).errors)
      .toContain('升级命令必须包含 {ipe} 占位符')
    expect(validateModel('X', { ...baseModel, patch_command: 'install activate patch x' }).errors)
      .toContain('补丁命令必须包含 {patch} 占位符')
  })

  it('renderCommand 替换占位符', () => {
    expect(renderCommand('boot {ipe} patch {patch}', 'v.ipe', 'p.bin')).toBe('boot v.ipe patch p.bin')
  })
})

describe('validateDhcpForm', () => {
  const form = {
    server_ip: '192.168.1.10',
    pool_start: '192.168.1.100',
    pool_end: '192.168.1.200',
    subnet: '255.255.255.0',
    gateway: '192.168.1.1',
    tftp: '',
    bootfile: 'scripts/ztp_script.py',
  }

  it('isIPv4 基本判定', () => {
    expect(isIPv4('192.168.1.1')).toBe(true)
    expect(isIPv4('192.168.1.256')).toBe(false)
    expect(isIPv4('192.168.1')).toBe(false)
  })

  it('合法表单无错误', () => {
    expect(validateDhcpForm(form).errors).toEqual([])
  })

  it('起止地址倒置 / 跨子网报错', () => {
    expect(validateDhcpForm({ ...form, pool_start: '192.168.1.200', pool_end: '192.168.1.100' }).errors)
      .toContain('地址池开始 192.168.1.200 不能大于结束 192.168.1.100')
    expect(validateDhcpForm({ ...form, pool_end: '192.168.2.10' }).errors)
      .toContain('地址池开始与结束不在同一子网')
  })

  it('服务器 IP 落在地址池内只告警不阻断', () => {
    const res = validateDhcpForm({ ...form, server_ip: '192.168.1.150' })
    expect(res.errors).toEqual([])
    expect(res.warnings.some((w) => w.includes('建议排除在池外'))).toBe(true)
  })
})
