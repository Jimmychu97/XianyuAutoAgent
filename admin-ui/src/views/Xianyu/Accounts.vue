<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, displayTime, notifyError, usePolling, type Account, type Status, type Tenant } from '@/api/xianyu'
import { useSessionStore } from '@/store/modules/session'
import './common.css'
const session=useSessionStore()
const {data,loading,error,refresh}=usePolling<Status>('/status',3000)
const {data:accounts,refresh:refreshAccounts}=usePolling<Account[]>('/admin/accounts',5000)
const tenants=ref<Tenant[]>([])
const busy=ref(false), dialog=ref(false), saving=ref(false), clearProxy=ref(false)
const form=reactive({id:'',tenant_id:'',name:'',enabled:true,proxy_url:''})
const canWrite=computed(()=>session.can('accounts.write'))
const selected=computed(()=>accounts.value?.find(a=>a.id===session.accountId))
async function login(){busy.value=true;try{await api('/login',{});ElMessage.success('已打开浏览器，请扫码确认');await refresh()}catch(e){notifyError(e)}finally{busy.value=false}}
async function toggle(){if(!data.value)return;try{await api('/control',{enabled:!data.value.auto_reply});await refresh();ElMessage.success('已更新自动回复状态')}catch(e){notifyError(e)}}
function edit(account?:Account){Object.assign(form,{id:account?.id||'',tenant_id:account?.tenant_id||session.principal?.tenant_id||tenants.value[0]?.id||'',name:account?.name||'',enabled:account?.enabled??true,proxy_url:''});clearProxy.value=false;dialog.value=true}
async function save(){saving.value=true;try{const payload:Record<string,unknown>={id:form.id||undefined,tenant_id:form.tenant_id,name:form.name,enabled:form.enabled};if(form.proxy_url.trim()||clearProxy.value)payload.proxy_url=form.proxy_url.trim();await api('/admin/accounts',payload);dialog.value=false;await session.load();await refreshAccounts();await refresh();ElMessage.success('账号配置已保存')}catch(e){notifyError(e)}finally{saving.value=false}}
function select(id:string){session.setAccount(id);window.location.reload()}
onMounted(async()=>{try{tenants.value=await api<Tenant[]>('/admin/tenants')}catch(e){notifyError(e)}})
</script>
<template><main class="admin-page">
  <div class="page-heading"><div><h1>账号与连接</h1><p>按租户管理闲鱼账号、登录凭证与固定网络出口</p></div><div><el-button :loading="loading" @click="refresh();refreshAccounts()">刷新状态</el-button><el-button v-if="canWrite" type="primary" @click="edit()">新增闲鱼账号</el-button></div></div>
  <el-alert v-if="error" :title="error" type="error" class="panel" :closable="false" />
  <el-card class="panel" shadow="never"><template #header><div class="panel-title">闲鱼账号列表 <el-tag type="info">{{ accounts?.length||0 }} 个账号</el-tag></div></template>
    <el-table :data="accounts||[]" empty-text="暂无闲鱼账号，请新建账号"><el-table-column prop="name" label="账号名称" min-width="150"/><el-table-column prop="tenant" label="所属租户" min-width="130"/><el-table-column prop="proxy" label="固定网络出口" min-width="190"/><el-table-column label="服务状态" width="120"><template #default="{row}"><el-tag :type="row.running?'success':row.enabled?'warning':'info'">{{row.running?'运行中':row.enabled?'待配置':'已停用'}}</el-tag></template></el-table-column><el-table-column label="操作" width="165"><template #default="{row}"><el-button link :type="row.id===session.accountId?'info':'primary'" :disabled="row.id===session.accountId" @click="select(row.id)">{{row.id===session.accountId?'当前账号':'切换查看'}}</el-button><el-button v-if="canWrite" link type="primary" @click="edit(row)">配置</el-button></template></el-table-column></el-table>
  </el-card>
  <el-card v-if="selected" class="panel" shadow="never"><template #header><div class="panel-title">当前账号 · {{ selected.name }} <el-tag :type="data?.connected?'success':'warning'">{{data?.connected?'已连接':'未连接'}}</el-tag></div></template>
    <el-descriptions :column="2" border><el-descriptions-item label="闲鱼身份">{{data?.account||'—'}}</el-descriptions-item><el-descriptions-item label="连接状态"><span class="status-dot" :class="{online:data?.connected}"/>{{data?.connected?'正常':'等待连接'}}</el-descriptions-item><el-descriptions-item label="最近心跳">{{displayTime(data?.heartbeat_at)}}</el-descriptions-item><el-descriptions-item label="账号出口">{{selected.proxy}}</el-descriptions-item></el-descriptions>
    <div v-if="canWrite" class="toolbar" style="margin:20px 0 0"><el-button type="primary" :loading="busy||data?.login_state==='waiting'" @click="login">扫码登录 / 更新凭证</el-button><el-button :disabled="!data" @click="toggle">{{data?.auto_reply?'暂停自动回复':'恢复自动回复'}}</el-button></div>
    <el-alert v-if="data?.login_state==='waiting'" style="margin-top:15px" title="浏览器已打开，请在手机闲鱼确认扫码。" type="info" :closable="false"/><el-alert v-else-if="data?.login_state==='success'" style="margin-top:15px" title="登录凭证已更新，账号服务正在连接。" type="success" :closable="false"/><el-alert v-else-if="data?.login_state==='failed'" style="margin-top:15px" title="扫码未完成，或登录身份与当前账号不一致。" type="warning" :closable="false"/>
    <el-alert v-if="selected&&!selected.configured" style="margin-top:15px" title="请先在模型配置填写该账号的 API Key，再进行扫码登录。" type="info" :closable="false"/>
  </el-card>
  <el-dialog v-model="dialog" :title="form.id?'闲鱼账号配置':'新增闲鱼账号'" width="520px"><el-form label-position="top"><el-form-item label="所属租户"><el-select v-model="form.tenant_id" style="width:100%" :disabled="!!form.id||!session.principal?.global"><el-option v-for="t in tenants" :key="t.id" :label="t.name" :value="t.id"/></el-select></el-form-item><el-form-item label="账号名称"><el-input v-model="form.name" placeholder="如 店铺 A"/></el-form-item><el-form-item label="固定代理地址"><el-input v-model="form.proxy_url" type="password" show-password placeholder="http://user:pass@host:port 或 socks5://host:port"/><span class="muted" style="font-size:12px">留空保留原设置。闲鱼消息、接口和扫码使用此账号的固定网络出口。</span><el-checkbox v-if="form.id" v-model="clearProxy" :disabled="!!form.proxy_url">清除代理，恢复直连</el-checkbox></el-form-item><el-form-item label="启用账号"><el-switch v-model="form.enabled"/></el-form-item></el-form><template #footer><el-button @click="dialog=false">取消</el-button><el-button :loading="saving" type="primary" @click="save">保存</el-button></template></el-dialog>
</main></template>
