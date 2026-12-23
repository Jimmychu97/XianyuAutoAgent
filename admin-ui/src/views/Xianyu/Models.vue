<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, notifyError, type ModelConfig } from '@/api/xianyu'
import { useSessionStore } from '@/store/modules/session'
import './common.css'
const session=useSessionStore()
const form = reactive({ model: '', base_url: '', api_key: '', simulate_typing: false })
const configured = ref(false)
const provider = ref('custom')
const saving = ref(false)
const testing = ref(false)
const testReply = ref('')
async function load() {
  if (!session.accountId) return
  try { const result = await api<ModelConfig>('/config'); Object.assign(form, result, { api_key: '' }); configured.value = result.api_key_configured; provider.value = result.base_url.includes('deepseek.com') ? 'deepseek' : result.base_url.includes('dashscope') ? 'qwen' : 'custom' }
  catch (e) { notifyError(e) }
}
function preset(value: string) {
  if (value === 'deepseek') { form.base_url = 'https://api.deepseek.com'; form.model = 'deepseek-flash' }
  if (value === 'qwen') { form.base_url = 'https://dashscope.aliyuncs.com/compatible-mode/v1'; form.model = 'qwen-max' }
}
async function save() {
  saving.value = true
  try { await api('/config', { ...form }); form.api_key = ''; await load(); ElMessage.success('模型配置已保存并应用') }
  catch (e) { notifyError(e) } finally { saving.value = false }
}
async function test() {
  testing.value = true; testReply.value = ''
  try { const result = await api<{reply:string}>('/config/test', {}); testReply.value = result.reply; ElMessage.success('模型测试成功') }
  catch (e) { notifyError(e) } finally { testing.value = false }
}
onMounted(load)
</script>
<template><main class="admin-page"><div class="page-heading"><div><h1>模型配置</h1><p>配置客服使用的 AI 模型和接口地址</p></div><el-button @click="load">重新读取</el-button></div>
  <el-card shadow="never" class="panel form-panel"><template #header><div class="panel-title">模型接口 <el-tag :type="configured ? 'success' : 'warning'">{{ configured ? '密钥已配置' : '等待配置' }}</el-tag></div></template>
    <el-form label-position="top" :model="form" :disabled="!session.can('models.write') || !session.accountId"><el-form-item label="模型平台"><el-select v-model="provider" style="width:100%" @change="preset"><el-option label="DeepSeek" value="deepseek" /><el-option label="通义千问（百炼）" value="qwen" /><el-option label="其他 OpenAI 兼容平台" value="custom" /></el-select></el-form-item><el-form-item label="API 地址"><el-input v-model="form.base_url" placeholder="https://api.deepseek.com" /></el-form-item><el-form-item label="模型名称"><el-input v-model="form.model" placeholder="deepseek-flash" /></el-form-item><el-form-item label="API Key"><el-input v-model="form.api_key" type="password" show-password :placeholder="configured ? '已保存密钥，留空继续使用' : '请输入 API Key'" /></el-form-item><el-form-item label="模拟人工输入延迟"><el-switch v-model="form.simulate_typing" /><span class="muted" style="margin-left:10px">根据回复长度延迟发送</span></el-form-item><div class="toolbar"><el-button type="primary" :loading="saving" @click="save">保存并应用</el-button><el-button :loading="testing" @click="test">测试已保存的模型</el-button></div></el-form><el-alert v-if="testReply" :title="`测试回复：${testReply}`" type="success" :closable="false" />
  </el-card>
</main></template>
<style scoped>.form-panel{max-width:720px}.form-panel :deep(.el-card__body){padding:24px}</style>
