<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, notifyError } from '@/api/xianyu'
import { useSessionStore } from '@/store/modules/session'
import './common.css'
const session=useSessionStore()
const options = [{key:'default',title:'普通客服',desc:'售前咨询、物流与售后问题'},{key:'price',title:'价格专家',desc:'价格协商与让步规则'},{key:'tech',title:'技术专家',desc:'商品参数与使用咨询'},{key:'classify',title:'意图分类',desc:'识别消息并分配处理专家'}]
const prompts = ref<Record<string,string>>({})
const original = ref<Record<string,string>>({})
const active = ref('default')
const saving = ref(false)
const dirty = computed(() => prompts.value[active.value] !== original.value[active.value])
async function load() {
  try { const result = await api<Record<string,string>>('/prompts'); prompts.value = { ...result }; original.value = { ...result } } catch (e) { notifyError(e) }
}
async function save() {
  saving.value = true
  try { const key = active.value; const result = await api<Record<string,string>>('/prompts', { name: key, content: prompts.value[key] }); original.value[key] = result[key]; ElMessage.success('提示词已保存，新的对话立即生效') }
  catch (e) { notifyError(e) } finally { saving.value = false }
}
onMounted(load)
</script>
<template><main class="admin-page"><div class="page-heading"><div><h1>提示词管理</h1><p>调整 AI 专家角色、表达方式和业务规则</p></div><el-button type="primary" :loading="saving" :disabled="!dirty || !session.can('prompts.write')" @click="save">保存当前提示词</el-button></div>
  <el-card shadow="never" class="panel"><el-tabs v-model="active"><el-tab-pane v-for="option in options" :key="option.key" :name="option.key" :label="option.title"><div class="prompt-heading"><div><strong>{{ option.title }}</strong><p class="muted">{{ option.desc }}</p></div><el-button link type="primary" :disabled="prompts[option.key] === original[option.key]" @click="prompts[option.key] = original[option.key]">撤销未保存修改</el-button></div><el-input v-model="prompts[option.key]" :readonly="!session.can('prompts.write')" type="textarea" :rows="20" resize="vertical" placeholder="输入提示词" /><div class="editor-footer"><span>{{ prompts[option.key]?.length || 0 }} 字符</span><span v-if="dirty">有未保存的修改</span></div></el-tab-pane></el-tabs></el-card>
</main></template>
<style scoped>.prompt-heading{display:flex;align-items:center;justify-content:space-between;margin:10px 0 15px}.prompt-heading strong{font-size:16px}.prompt-heading p{margin:6px 0 0;font-size:13px}.editor-footer{display:flex;justify-content:space-between;margin-top:11px;color:var(--el-text-color-secondary);font-size:12px}</style>
