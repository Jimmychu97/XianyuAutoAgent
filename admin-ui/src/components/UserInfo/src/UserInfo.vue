<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useSessionStore } from '@/store/modules/session'
import { api, notifyError } from '@/api/xianyu'
const session=useSessionStore()
const router=useRouter()
const selected=computed(()=>session.accountId)
const passwordDialog=ref(false)
const password=reactive({old_password:'',new_password:''})
function switchAccount(id: string) { session.setAccount(id); window.location.reload() }
async function logout() { try { await session.logout(); await router.replace('/login') } catch(e) { notifyError(e) } }
async function changePassword() {
  try { await api('/auth/password',password); ElMessage.success('密码已修改，请重新登录'); passwordDialog.value=false; await session.load(); await router.replace('/login') } catch(e) { notifyError(e) }
}
</script>
<template>
  <div class="local-profile"><el-select v-if="session.accounts.length" :model-value="selected" size="small" filterable style="width:180px" @change="switchAccount"><el-option v-for="a in session.accounts" :key="a.id" :label="`${a.name} · ${a.tenant}`" :value="a.id" /></el-select><el-dropdown trigger="click"><div class="user-label"><span class="profile-avatar">{{ session.principal?.username?.slice(0,1).toUpperCase() || 'U' }}</span><span>{{ session.principal?.username || '' }}</span></div><template #dropdown><el-dropdown-menu><el-dropdown-item disabled>{{ session.principal?.role }}</el-dropdown-item><el-dropdown-item @click="passwordDialog=true">修改密码</el-dropdown-item><el-dropdown-item divided @click="logout">退出登录</el-dropdown-item></el-dropdown-menu></template></el-dropdown></div>
  <el-dialog v-model="passwordDialog" title="修改登录密码" width="420px" append-to-body><el-form label-position="top"><el-form-item label="原密码"><el-input v-model="password.old_password" type="password" show-password /></el-form-item><el-form-item label="新密码"><el-input v-model="password.new_password" type="password" show-password /></el-form-item></el-form><template #footer><el-button @click="passwordDialog=false">取消</el-button><el-button type="primary" @click="changePassword">保存</el-button></template></el-dialog>
</template>
<style scoped>.local-profile{display:flex;align-items:center;gap:12px;padding:0 12px;font-size:13px}.user-label{display:flex;align-items:center;gap:7px;cursor:pointer}.profile-avatar{background:#fff1c3;color:#8c6515;border-radius:50%;display:grid;place-items:center;width:29px;height:29px;font-weight:700}</style>
