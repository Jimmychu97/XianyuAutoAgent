<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, displayTime, notifyError, usePolling, type Chat, type Message } from '@/api/xianyu'
import { useSessionStore } from '@/store/modules/session'
import './common.css'
const session=useSessionStore()
const { data, loading, error, refresh } = usePolling<Chat[]>('/chats', 5000)
const keyword = ref('')
const active = ref('')
const messages = ref<Message[]>([])
const messageLoading = ref(false)
const selected = computed(() => data.value?.find(c => c.chat_id === active.value))
const filtered = computed(() => (data.value || []).filter(c => `${c.item_title} ${c.chat_id} ${c.last_message}`.toLowerCase().includes(keyword.value.toLowerCase())))
async function select(chat: Chat) {
  active.value = chat.chat_id
  await loadMessages(chat.chat_id)
}
async function loadMessages(id: string) {
  messageLoading.value = true
  try { const rows = await api<Message[]>(`/chats/${encodeURIComponent(id)}`); if (active.value === id) messages.value = rows }
  catch (e) { notifyError(e) } finally { messageLoading.value = false }
}
watch(data, rows => {
  if (!rows?.length) { active.value = ''; messages.value = []; return }
  if (!active.value || !rows.some(c => c.chat_id === active.value)) select(rows[0])
  else loadMessages(active.value)
})
async function toggle() {
  if (!selected.value) return
  try { await api('/chat-mode', { chat_id: active.value, manual: !selected.value.manual }); ElMessage.success('接管模式已更新'); await refresh() }
  catch (e) { notifyError(e) }
}
</script>
<template><main class="admin-page">
  <div class="page-heading"><div><h1>会话管理</h1><p>查看买家消息、客服回复与议价记录</p></div><el-button :loading="loading" @click="refresh">刷新会话</el-button></div>
  <el-alert v-if="error" :title="error" class="panel" type="error" :closable="false" />
  <div class="chat-grid">
    <el-card shadow="never" class="chat-list"><template #header><div class="panel-title">全部会话 <el-tag type="info">{{ data?.length || 0 }}</el-tag></div></template>
      <el-input v-model="keyword" placeholder="搜索商品或聊天内容" clearable style="margin-bottom:14px" />
      <el-empty v-if="!filtered.length" description="暂无会话" :image-size="85" />
      <button v-for="chat in filtered" :key="chat.chat_id" class="conversation" :class="{ active: chat.chat_id === active }" @click="select(chat)"><div class="chat-avatar">鱼</div><div class="chat-summary"><strong>{{ chat.item_title || `会话 ${chat.chat_id}` }}</strong><span>{{ chat.last_message }}</span><small>{{ displayTime(chat.updated_at) }}</small></div><el-tag v-if="chat.manual" size="small" type="warning">人工</el-tag></button>
    </el-card>
    <el-card shadow="never" class="chat-detail"><template #header><div class="panel-title"><div><strong>{{ selected?.item_title || (selected ? `会话 ${active}` : '聊天详情') }}</strong><div v-if="selected" class="muted" style="font-size:12px;font-weight:400;margin-top:6px">已记录 {{ selected.message_count }} 条消息 · 议价 {{ selected.bargain_count }} 次</div></div><el-button v-if="selected && session.can('chats.write')" size="small" :type="selected.manual ? 'primary' : 'warning'" @click="toggle">{{ selected.manual ? '恢复 AI 回复' : '人工接管' }}</el-button></div></template>
      <el-empty v-if="!selected" description="收到买家消息后，会话将在这里显示" :image-size="120" />
      <div v-else v-loading="messageLoading" class="message-area"><div v-for="message in messages" :key="message.id" class="message-row" :class="{ assistant: message.role === 'assistant' }"><div class="bubble-meta">{{ message.role === 'user' ? '买家' : '卖家 / AI' }} · {{ displayTime(message.timestamp) }}</div><div class="bubble">{{ message.content }}</div></div></div>
    </el-card>
  </div>
</main></template>
<style scoped>
.chat-grid{display:grid;grid-template-columns:minmax(260px, .85fr) minmax(0,1.8fr);gap:16px;min-height:560px}.chat-list,.chat-detail{border-radius:10px}.conversation{width:100%;display:flex;align-items:center;gap:10px;padding:13px 8px;background:transparent;border:0;border-bottom:1px solid var(--el-border-color-lighter);text-align:left;cursor:pointer;border-radius:6px}.conversation:hover,.conversation.active{background:var(--el-color-primary-light-9)}.chat-avatar{width:35px;height:35px;background:#fff1c1;color:#896522;border-radius:9px;display:grid;place-items:center;font-weight:bold;flex:none}.chat-summary{flex:1;display:grid;gap:5px;min-width:0;color:var(--el-text-color-primary)}.chat-summary strong,.chat-summary span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.chat-summary span,.chat-summary small{font-size:12px;color:var(--el-text-color-secondary)}.message-area{height:470px;overflow:auto;padding:5px 8px}.message-row{display:flex;flex-direction:column;align-items:flex-start;margin:10px 0 20px}.message-row.assistant{align-items:flex-end}.bubble-meta{font-size:11px;color:var(--el-text-color-secondary);margin-bottom:6px}.bubble{background:var(--el-fill-color-light);padding:11px 14px;border-radius:4px 11px 11px;max-width:76%;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.6}.assistant .bubble{background:var(--el-color-primary-light-9);border-radius:11px 4px 11px 11px}@media(max-width:800px){.chat-grid{grid-template-columns:1fr}}
</style>
