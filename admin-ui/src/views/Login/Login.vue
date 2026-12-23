<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useSessionStore } from '@/store/modules/session'
import { useRouter } from 'vue-router'
const session = useSessionStore()
const router = useRouter()
const form = reactive({ username: '', password: '' })
const loading = ref(false)
const error = ref('')
async function signIn() {
  if (!form.username || !form.password) { error.value = '请输入用户名和密码'; return }
  loading.value = true; error.value = ''
  try { await session.signIn(form.username, form.password); await router.replace(session.principal?.routes[0] || '/dashboard') }
  catch (e) { error.value = e instanceof Error ? e.message : '登录失败' }
  finally { loading.value = false }
}
</script>
<template>
  <main class="login-shell">
    <section class="login-brand"><div class="login-wordmark"><span>鱼</span> 闲鱼智能客服</div><div class="brand-center"><div class="brand-icon">鱼</div><h1>智能客服管理平台</h1><p>统一管理租户、闲鱼账号和 AI 客服</p><div class="brand-lines"><span>独立账号</span><span>权限分组</span><span>实时监控</span></div></div><div class="brand-footer">XianyuAutoAgent</div></section>
    <section class="login-side"><el-card shadow="never" class="login-card"><h2>登录管理后台</h2><p>使用管理员或租户用户账号登录</p><el-form label-position="top" @submit.prevent="signIn"><el-form-item label="用户名"><el-input v-model="form.username" autocomplete="username" placeholder="请输入用户名" size="large" /></el-form-item><el-form-item label="密码"><el-input v-model="form.password" autocomplete="current-password" type="password" show-password placeholder="请输入密码" size="large" /></el-form-item><el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-bottom:18px" /><el-button type="primary" size="large" native-type="submit" :loading="loading" style="width:100%">登录</el-button></el-form><div class="login-note">本地管理控制台 · 账号数据按租户隔离</div></el-card></section>
  </main>
</template>
<style scoped>
.login-shell{height:100%;display:grid;grid-template-columns:minmax(340px, 1.1fr) minmax(360px, 1fr);overflow:auto;background:#f4f7f8}.login-brand{background:radial-gradient(ellipse at 60% 44%,#285760 0%,#142b35 58%);color:white;display:flex;flex-direction:column;justify-content:space-between;padding:36px;position:relative;overflow:hidden}.login-wordmark{display:flex;align-items:center;gap:10px;font-size:19px;font-weight:650}.login-wordmark span,.brand-icon{display:grid;place-items:center;background:#ffdf74;color:#22353e;font-weight:800;border-radius:11px}.login-wordmark span{width:36px;height:36px;font-size:23px}.brand-center{align-self:center;text-align:center}.brand-icon{height:88px;width:88px;font-size:49px;margin:0 auto 28px;border-radius:24px;box-shadow:0 0 0 12px #ffffff0d}.brand-center h1{font-size:31px;margin:0 0 13px;font-weight:650;letter-spacing:-1px}.brand-center p{color:#b1cbd1;font-size:15px}.brand-lines{display:flex;justify-content:center;gap:13px;margin-top:25px;flex-wrap:wrap}.brand-lines span{border:1px solid #ffffff25;color:#d5e6e7;border-radius:20px;padding:7px 13px;font-size:12px}.brand-footer{color:#91adb1;font-size:12px}.login-side{display:grid;place-items:center;padding:30px}.login-card{width:min(400px,100%);box-sizing:border-box;border-radius:14px}.login-card :deep(.el-card__body){padding:35px}.login-card h2{margin:0 0 8px;font-size:25px;color:var(--el-text-color-primary)}.login-card p{margin:0 0 27px;font-size:13px;color:var(--el-text-color-secondary)}.login-note{font-size:12px;color:var(--el-text-color-secondary);text-align:center;margin-top:25px}@media(max-width:780px){.login-shell{grid-template-columns:1fr}.login-brand{display:none}.login-side{padding:20px}}
</style>
