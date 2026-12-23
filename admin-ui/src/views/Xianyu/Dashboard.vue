<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api, displayTime, notifyError, usePolling, type Dashboard } from '@/api/xianyu'
import { Icon } from '@/components/Icon'
import { useSessionStore } from '@/store/modules/session'
import './common.css'

const router = useRouter()
const session = useSessionStore()
const { data, loading, error, refresh } = usePolling<Dashboard>('/dashboard')
const busy = ref(false)
const status = computed(() => data.value?.status)
const cards = computed(() => [
  { title: '今日消息', value: data.value?.stats.today, icon: 'carbon:chat', color: '#168a80', bg: '#e5f6f2' },
  { title: '会话总数', value: data.value?.stats.chats, icon: 'carbon:user-multiple', color: '#4774be', bg: '#eaf1ff' },
  { title: '已记录回复', value: data.value?.stats.replies, icon: 'carbon:reply', color: '#a66b24', bg: '#fff3df' },
  { title: '缓存商品', value: data.value?.stats.items, icon: 'carbon:shopping-bag', color: '#7462bd', bg: '#f0ecff' }
])
const days = computed(() => {
  const rows = data.value?.stats.daily || []
  return Array.from({ length: 7 }, (_, i) => {
    const d = new Date(); d.setDate(d.getDate() - (6 - i))
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    return { label: `${d.getMonth() + 1}/${d.getDate()}`, ...rows.find(r => r.date === key), date: key }
  })
})
const chartMax = computed(() => Math.max(2, ...days.value.map(d => d.messages || 0)))
const quickActions = computed(() => [{path:'/chats',name:'查看聊天记录',icon:'carbon:chat',permission:'chats.read'},{path:'/items',name:'管理商品规则',icon:'carbon:shopping-bag',permission:'items.read'},{path:'/models',name:'配置 AI 模型',icon:'carbon:ai',permission:'models.read'},{path:'/logs',name:'查看运行日志',icon:'carbon:terminal',permission:'logs.read'}].filter(action=>session.can(action.permission)))
async function toggle() {
  if (!status.value) return
  busy.value = true
  try { await api('/control', { enabled: !status.value.auto_reply }); ElMessage.success('运行模式已更新'); await refresh() }
  catch (e) { notifyError(e) } finally { busy.value = false }
}
</script>
<template>
  <main class="admin-page">
    <div class="page-heading"><div><h1>工作台</h1><p>查看闲鱼客服的实时运行情况</p></div><el-button :loading="loading" @click="refresh">刷新数据</el-button></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="panel" />
    <div class="status-hero">
      <div><div class="hero-label"><span class="status-dot" :class="{ online: status?.connected }" />{{ status?.connected ? '闲鱼连接正常' : '等待连接' }}</div>
        <h2>{{ !status?.connected ? '等待闲鱼账号连接' : status.auto_reply ? 'AI 客服正在值守' : '自动回复已暂停' }}</h2>
        <p>当前模型 <strong>{{ status?.model || '—' }}</strong><span class="hero-divider">·</span>账号 {{ status?.account || '—' }}</p>
      </div><div class="hero-actions"><div class="hero-heartbeat">最近心跳 {{ displayTime(status?.heartbeat_at) }}</div><el-button v-if="session.can('accounts.write')" :loading="busy" :disabled="!status || !session.accountId" @click="toggle">{{ status?.auto_reply ? '暂停自动回复' : '恢复自动回复' }}</el-button><el-button v-if="session.can('accounts.read')" type="primary" @click="router.push('/accounts')">连接管理</el-button></div>
    </div>
    <div class="metric-grid">
      <el-card v-for="card in cards" :key="card.title" shadow="never" class="metric-card">
        <div class="metric-top"><span>{{ card.title }}</span><span class="metric-icon" :style="{ background: card.bg, color: card.color }"><Icon :icon="card.icon" :size="22" /></span></div>
        <div class="metric-value">{{ card.value ?? '—' }}</div>
      </el-card>
    </div>
    <div class="dashboard-grid">
      <el-card shadow="never" class="panel"><template #header><div class="panel-title">最近 7 天消息趋势 <span class="chart-legend"><i />消息 <i class="reply-key" />回复</span></div></template>
        <div class="chart" role="img" aria-label="最近七天消息数与回复数柱状图">
          <div class="chart-axis"><span>{{ chartMax }}</span><span>{{ Math.round(chartMax / 2) }}</span><span>0</span></div>
          <div class="chart-grid"><div v-for="day in days" :key="day.date" class="chart-column"><div class="bars"><div class="bar" :title="`消息 ${day.messages || 0}`" :style="{ height: `${(day.messages || 0) / chartMax * 100}%` }" /><div class="bar reply-bar" :title="`回复 ${day.replies || 0}`" :style="{ height: `${(day.replies || 0) / chartMax * 100}%` }" /></div><span>{{ day.label }}</span></div></div>
        </div>
        <div v-if="!data?.stats.messages" class="empty-hint">收到买家消息后将显示趋势数据</div>
      </el-card>
      <el-card shadow="never" class="panel"><template #header><div class="panel-title">快捷操作</div></template>
        <div class="quick-actions"><button v-for="action in quickActions" :key="action.path" @click="router.push(action.path)"><Icon :icon="action.icon" :size="21" /><span>{{ action.name }}</span><span class="arrow">›</span></button></div>
      </el-card>
    </div>
    <el-card v-if="session.can('chats.read')" shadow="never" class="panel"><template #header><div class="panel-title">最近会话<el-button link type="primary" @click="router.push('/chats')">查看全部</el-button></div></template>
      <el-table :data="data?.recent || []" empty-text="暂无会话，收到买家消息后自动显示"><el-table-column label="商品" min-width="150"><template #default="{ row }">{{ row.item_title || row.item_id }}</template></el-table-column><el-table-column prop="last_message" label="最新消息" min-width="230" show-overflow-tooltip /><el-table-column label="更新时间" min-width="165"><template #default="{ row }">{{ displayTime(row.updated_at) }}</template></el-table-column></el-table>
    </el-card>
  </main>
</template>
<style scoped>
.status-hero { border: 1px solid #cce9e4; background: linear-gradient(105deg,#eaf8f5 0%,#f6fbfa 62%,#eef7ff 100%); border-radius: 12px; padding: 22px 25px; display:flex; align-items:center; justify-content:space-between; gap:18px; flex-wrap:wrap; margin-bottom:20px; color:#1b3c3b; }
.hero-label { font-size:13px; font-weight:600; color:#27766a; display:flex; align-items:center; }.status-hero h2{font-size:25px;margin:12px 0 9px;letter-spacing:-.4px;} .status-hero p{margin:0;color:#547574;font-size:13px;}.hero-divider{margin:0 9px;}.hero-actions{ text-align:right; }.hero-heartbeat{font-size:12px;color:#607f7f;margin-bottom:11px;}
.metric-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin-bottom:18px}.metric-card{border-radius:10px}.metric-top{display:flex;justify-content:space-between;align-items:center;color:var(--el-text-color-secondary);font-size:13px}.metric-icon{border-radius:10px;width:40px;height:40px;display:grid;place-items:center}.metric-value{font-size:32px;font-weight:650;margin-top:7px;line-height:1.25;letter-spacing:-1px;}
.dashboard-grid{display:grid;grid-template-columns: 1.75fr 1fr;gap:16px}.chart{height:190px;display:flex;gap:12px;padding-top:9px}.chart-axis{width:25px;display:flex;flex-direction:column;justify-content:space-between;color:var(--el-text-color-secondary);font-size:11px;padding-bottom:22px}.chart-grid{flex:1;display:flex;justify-content:space-around;background:repeating-linear-gradient(to top,transparent 0,transparent calc(50% - 1px),var(--el-border-color-lighter) 50%);background-size:100% calc(100% - 22px);background-repeat:no-repeat;}.chart-column{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:7px;width:13%;color:var(--el-text-color-secondary);font-size:12px}.bars{flex:1;width:100%;display:flex;align-items:flex-end;justify-content:center;gap:4px}.bar{width:15px;min-height:2px;border-radius:4px 4px 0 0;background:#b8d4e8}.reply-bar{background:#168a80}.chart-legend{display:flex;align-items:center;gap:5px;font-size:12px;font-weight:400;color:var(--el-text-color-secondary)}.chart-legend i{background:#b8d4e8;width:9px;height:9px;border-radius:2px}.chart-legend .reply-key{background:#168a80;margin-left:9px}.quick-actions{display:grid;gap:10px}.quick-actions button{display:flex;align-items:center;gap:11px;cursor:pointer;border:1px solid var(--el-border-color-light);background:var(--el-bg-color);padding:13px 12px;border-radius:7px;color:var(--el-text-color-primary);text-align:left;transition:background .15s}.quick-actions button:hover{background:var(--el-fill-color-light)}.quick-actions button .arrow{margin-left:auto;color:#8a9c9c;font-size:22px;line-height:15px}
@media(max-width:1050px){.metric-grid{grid-template-columns:repeat(2,1fr)}.dashboard-grid{grid-template-columns:1fr}}@media(max-width:540px){.metric-grid{grid-template-columns:1fr}.hero-actions{text-align:left}}
</style>
