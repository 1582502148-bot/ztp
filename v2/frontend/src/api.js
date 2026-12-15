// 与后端同源：开发期走 vite proxy，打包后由 FastAPI 静态托管
const headers = { 'Content-Type': 'application/json' }

export async function request(path, method = 'GET', body) {
  const res = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch (e) {
    data = { ok: res.ok, message: text }
  }
  if (!res.ok) {
    const err = new Error((data && data.message) || `请求失败（HTTP ${res.status}）`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

export const get = (path) => request(path)
export const post = (path, body = {}) => request(path, 'POST', body)
export const put = (path, body = {}) => request(path, 'PUT', body)

// pywebview 注入的原生能力（浏览器里为空，调用前先判断）
export function native() {
  return (window.pywebview && window.pywebview.api) || null
}
