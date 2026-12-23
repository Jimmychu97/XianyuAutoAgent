import { createRouter, createWebHashHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import type { App } from 'vue'
import { Layout } from '@/utils/routerHelper'

export const constantRouterMap: AppRouteRecordRaw[] = [
  { path: '/', redirect: '/dashboard', name: 'Root', meta: { hidden: true } },
  { path: '/login', name: 'Login', component: () => import('@/views/Login/Login.vue'), meta: { hidden: true, title: '登录' } },
  {
    path: '/redirect', component: Layout, name: 'Redirect', meta: { hidden: true },
    children: [{ path: '/redirect/:path(.*)', name: 'RedirectPage', component: () => import('@/views/Redirect/Redirect.vue'), meta: {} }]
  },
  { path: '/404', name: 'NoFind', component: () => import('@/views/Error/404.vue'), meta: { hidden: true, title: '404' } }
]

const page = (path: string, name: string, title: string, icon: string, component: () => Promise<any>): AppRouteRecordRaw => ({
  path, name: `${name}Layout`, component: Layout,
  meta: { title, icon },
  children: [{ path: '', name, component, meta: { title, icon, affix: name === 'Dashboard', noCache: true } }]
})

export const asyncRouterMap: AppRouteRecordRaw[] = [
  page('/dashboard', 'Dashboard', '工作台', 'carbon:dashboard', () => import('@/views/Xianyu/Dashboard.vue')),
  page('/accounts', 'Accounts', '账号与连接', 'carbon:user-avatar', () => import('@/views/Xianyu/Accounts.vue')),
  page('/chats', 'Chats', '会话管理', 'carbon:chat', () => import('@/views/Xianyu/Chats.vue')),
  page('/items', 'Items', '商品管理', 'carbon:shopping-bag', () => import('@/views/Xianyu/Items.vue')),
  page('/models', 'Models', '模型配置', 'carbon:ai', () => import('@/views/Xianyu/Models.vue')),
  page('/prompts', 'Prompts', '提示词管理', 'carbon:document', () => import('@/views/Xianyu/Prompts.vue')),
  page('/logs', 'Logs', '运行日志', 'carbon:terminal', () => import('@/views/Xianyu/Logs.vue'))
  ,page('/tenants', 'Tenants', '租户管理', 'carbon:enterprise', () => import('@/views/Xianyu/Tenants.vue'))
  ,page('/users', 'Users', '用户管理', 'carbon:user-multiple', () => import('@/views/Xianyu/Users.vue'))
  ,page('/roles', 'Roles', '权限组管理', 'carbon:security', () => import('@/views/Xianyu/Roles.vue'))
]

const router = createRouter({
  history: createWebHashHistory(),
  routes: [...constantRouterMap, ...asyncRouterMap, { path: '/:path(.*)*', redirect: '/404' }] as RouteRecordRaw[],
  scrollBehavior: () => ({ left: 0, top: 0 })
})

export const resetRouter = () => {}
export const setupRouter = (app: App<Element>) => app.use(router)
export default router
