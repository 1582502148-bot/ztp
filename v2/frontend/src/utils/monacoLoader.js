// Monaco 懒加载（MonacoBox 与 DiffBox 共用；同一 chunk 只下载一次，worker 完全自托管）
let monacoPromise = null
let monaco = null

// H3C Comware CLI 高亮：关键字、VLAN 接口、IP、脚本路径
const COMWARE_MONARCH = {
  defaultToken: '',
  tokenizer: {
    root: [
      [/^\s*#.*$/, 'comment'],
      [/\bX\.X\.X\.X\b/, 'invalid'],
      [/\b(?:interface|quit|dhcp|enable|network|gateway-list|tftp-server|bootfile-name|dns-list|ip|address|save|force|server|ip-pool|vlan|port|description|shutdown|undo)\b/, 'keyword'],
      [/\b(?:Vlan-interface\d+|ztp)\b/, 'type'],
      [/\b\d{1,3}(?:\.\d{1,3}){3}\b/, 'number'],
      [/\bscripts\/[\w.]+/, 'string'],
      [/<[^>]+>/, 'string'],
    ],
  },
}

export function loadMonaco() {
  if (!monacoPromise) {
    monacoPromise = Promise.all([
      // editor.api 只含编辑器核心 + Monarch 高亮（不拖 ts/css/html/json 语言服务）
      import('monaco-editor/editor/editor.api.js'),
      import('monaco-editor/editor/editor.worker.js?worker'),
      // 只注册需要的语法：Python 脚本、XML 报文（按需 chunk，不引全量语言包）
      import('monaco-editor/languages/definitions/python/register.js'),
      import('monaco-editor/languages/definitions/xml/register.js'),
    ]).then(([m, w]) => {
      self.MonacoEnvironment = {
        getWorker() {
          return new w.default()
        },
      }
      monaco = m
      if (!monaco.languages.getLanguages().some((l) => l.id === 'comware')) {
        monaco.languages.register({ id: 'comware' })
        monaco.languages.setMonarchTokensProvider('comware', COMWARE_MONARCH)
      }
      return monaco
    })
  }
  return monacoPromise
}

export function applyMonacoTheme(dark) {
  if (monaco) monaco.editor.setTheme(dark ? 'vs-dark' : 'vs')
}

// 统一的编辑器基础配置：行号、折叠、MiniMap、查找替换都在这里开
export function baseEditorOptions(dark) {
  return {
    theme: dark ? 'vs-dark' : 'vs',
    lineNumbers: 'on',
    folding: true,
    showFoldingControls: 'mouseover',
    minimap: { enabled: true, scale: 1, showSlider: 'mouseover' },
    scrollBeyondLastLine: false,
    fontSize: 12.5,
    fontFamily: "'JetBrains Mono','Cascadia Code',Consolas,monospace",
    automaticLayout: true,
    renderLineHighlight: 'none',
    lineDecorationsWidth: 8,
    overviewRulerBorder: false,
    hideCursorInOverviewRuler: true,
    scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 },
    padding: { top: 8, bottom: 8 },
    find: { addExtraSpaceOnTop: false, autoFindInSelection: 'never' },
  }
}
