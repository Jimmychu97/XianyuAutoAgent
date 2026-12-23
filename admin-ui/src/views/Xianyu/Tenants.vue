<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, notifyError, usePolling, type Account, type Tenant } from '@/api/xianyu'
import './common.css'
const {data,loading,error,refresh}=usePolling<Tenant[]>('/admin/tenants',0)
const {data:accounts,refresh:refreshAccounts}=usePolling<Account[]>('/admin/accounts',0)
const dialog=ref(false), name=ref(''), saving=ref(false)
const rows=computed(()=> (data.value||[]).map(t=>({...t,accounts:(accounts.value||[]).filter(a=>a.tenant_id===t.id).length})))
async function create(){saving.value=true;try{await api('/admin/tenants',{name:name.value});name.value='';dialog.value=false;await refresh();ElMessage.success('租户已创建')}catch(e){notifyError(e)}finally{saving.value=false}}
</script>
<template><main class="admin-page"><div class="page-heading"><div><h1>租户管理</h1><p>为不同店铺或业务团队建立独立的数据空间</p></div><div><el-button :loading="loading" @click="refresh();refreshAccounts()">刷新列表</el-button><el-button type="primary" @click="dialog=true">新增租户</el-button></div></div><el-alert v-if="error" :title="error" type="error" class="panel" :closable="false"/><el-card shadow="never" class="panel"><el-table :data="rows"><el-table-column prop="name" label="租户名称" min-width="200"/><el-table-column prop="id" label="租户标识" min-width="240"/><el-table-column prop="accounts" label="闲鱼账号数量" width="160"/></el-table></el-card><el-dialog v-model="dialog" title="新增租户" width="440px"><el-form label-position="top"><el-form-item label="租户名称"><el-input v-model="name" placeholder="如 北区运营团队"/></el-form-item></el-form><template #footer><el-button @click="dialog=false">取消</el-button><el-button :loading="saving" type="primary" @click="create">创建租户</el-button></template></el-dialog></main></template>
