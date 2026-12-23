import router from './router'
import { useTitle } from '@/hooks/web/useTitle'
import { useNProgress } from '@/hooks/web/useNProgress'
import { usePermissionStoreWithOut } from '@/store/modules/permission'
import { useSessionStoreWithOut } from '@/store/modules/session'

const { start, done } = useNProgress()
router.beforeEach(async (to) => {
  start()
  const session = useSessionStoreWithOut()
  const authenticated = await session.load()
  const permissionStore = usePermissionStoreWithOut()
  if (!authenticated) {
    permissionStore.setIsAddRouters(false)
    if (to.path !== '/login') return { path: '/login', query: { redirect: to.path } }
    return true
  }
  const routes = session.principal?.routes || []
  await permissionStore.generateRoutes('frontEnd', routes)
  permissionStore.setIsAddRouters(true)
  if (to.path === '/login') return routes.includes(String(to.query.redirect)) ? String(to.query.redirect) : (routes[0] || '/404')
  if (to.path !== '/404' && !to.path.startsWith('/redirect') && !routes.includes(to.path)) return '/404'
})
router.afterEach((to) => {
  useTitle(String(to.meta.title || '闲鱼智能客服'))
  done()
})
