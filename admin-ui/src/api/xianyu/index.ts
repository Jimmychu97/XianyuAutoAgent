import { ElMessage } from 'element-plus'
import { onMounted, onUnmounted, ref } from 'vue'

export interface Status {
  connected: boolean
  auto_reply: boolean
  account: string
  model: string
  heartbeat_at: number | null
  uptime: number
  login_state: string
}
export interface Chat {
  chat_id: string
  item_id: string
  item_title: string
  updated_at: string
  last_message: string
  message_count: number
  bargain_count: number
  manual: boolean
}
export interface Message { id: number; role: string; content: string; timestamp: string }
export interface Item {
  item_id: string; title: string; price: number; stock: number | null; description: string
  last_updated: string; auto_reply: boolean; min_price: number | null
  listed: boolean; detail_complete: boolean; item_status: number | string | null
}
export interface ItemSyncStatus { state: 'idle' | 'running' | 'success' | 'failed'; count: number; pages: number; message: string; finished_at: number | null }
export interface ModelConfig { model: string; base_url: string; api_key_configured: boolean; simulate_typing: boolean }
export interface LogEntry { time: string; level: string; message: string }
export interface Dashboard {
  status: Status
  stats: { chats: number; messages: number; replies: number; today: number; items: number; daily: { date: string; messages: number; replies: number }[] }
  recent: Chat[]
}
export interface Account { id: string; tenant_id: string; tenant: string; name: string; enabled: boolean; configured: boolean; running: boolean; proxy: string; proxy_configured: boolean }
export interface Tenant { id: string; name: string }
export interface Role { id: string; name: string; scope: string; permissions: string[]; builtin: boolean }
export interface AdminUser { id: string; username: string; role_id: string; role: string; tenant_id: string | null; tenant: string | null; enabled: boolean }
export interface Principal { id: string; username: string; role_id: string; role: string; tenant_id: string | null; global: boolean; permissions: string[]; routes: string[]; accounts: Account[] }

export class AuthenticationError extends Error {}

export async function api<T>(path: string, data?: object): Promise<T> {
  const account = sessionStorage.getItem('xianyu-account') || ''
  const headers: Record<string, string> = { 'X-Xianyu-Admin': '1' }
  if (account) headers['X-Xianyu-Account'] = account
  if (data !== undefined) headers['Content-Type'] = 'application/json'
  const response = await fetch(`/api${path}`, { headers, credentials: 'same-origin', ...(data === undefined ? {} : { method: 'POST', body: JSON.stringify(data) }) })
  const result = await response.json()
  if (response.status === 401) {
    if (!path.startsWith('/auth/')) window.location.hash = '#/login'
    throw new AuthenticationError(result.error || '请先登录')
  }
  if (!response.ok) throw new Error(result.error || '请求失败')
  return result as T
}

export function notifyError(error: unknown) {
  ElMessage.error(error instanceof Error ? error.message : '请求失败')
}

export function usePolling<T>(path: string, interval = 5000) {
  const data = ref<T>()
  const loading = ref(false)
  const error = ref('')
  let timer: number | undefined
  const refresh = async () => {
    if (loading.value) return
    loading.value = true
    try {
      data.value = await api<T>(path) as any
      error.value = ''
    } catch (e) {
      error.value = e instanceof Error ? e.message : '服务连接失败'
    } finally { loading.value = false }
  }
  onMounted(() => { refresh(); if (interval) timer = window.setInterval(refresh, interval) })
  onUnmounted(() => window.clearInterval(timer))
  return { data, loading, error, refresh }
}

export function displayTime(value?: string | number | null) {
  if (!value) return '—'
  const date = new Date(typeof value === 'number' ? value * 1000 : value)
  return Number.isNaN(date.valueOf()) ? String(value) : date.toLocaleString('zh-CN', { hour12: false })
}
