<script setup lang="ts">
import { computed, ref } from 'vue'
import { usePolling, type LogEntry } from '@/api/xianyu'
import './common.css'
const { data, error, loading, refresh } = usePolling<LogEntry[]>('/logs', 3000)
const keyword = ref('')
const level = ref('all')
const filtered = computed(() => [...(data.value || [])].reverse().filter(r => (level.value === 'all' || r.level === level.value) && r.message.toLowerCase().includes(keyword.value.toLowerCase())))
const tag = (value: string) => value === 'ERROR' || value === 'CRITICAL' ? 'danger' : value === 'WARNING' ? 'warning' : 'info'
</script>
<template><main class="admin-page"><div class="page-heading"><div><h1>运行日志</h1><p>查看服务连接、消息处理及模型运行事件 · 每 3 秒自动更新</p></div><el-button :loading="loading" @click="refresh">立即刷新</el-button></div>
  <el-alert v-if="error" :title="error" class="panel" type="error" :closable="false" />
  <el-card class="panel" shadow="never"><div class="toolbar"><el-select v-model="level" style="width:150px"><el-option label="全部等级" value="all" /><el-option label="INFO" value="INFO" /><el-option label="WARNING" value="WARNING" /><el-option label="ERROR" value="ERROR" /></el-select><el-input v-model="keyword" placeholder="搜索日志内容" clearable style="max-width:300px" /><span class="muted">{{ filtered.length }} 条记录</span></div>
    <el-table :data="filtered" height="520" empty-text="暂无运行日志" stripe><el-table-column prop="time" label="时间" width="175" /><el-table-column label="等级" width="115"><template #default="{ row }"><el-tag :type="tag(row.level)" size="small">{{ row.level }}</el-tag></template></el-table-column><el-table-column prop="message" label="日志内容" min-width="330" /></el-table>
  </el-card>
</main></template>
