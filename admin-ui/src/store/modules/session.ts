import { defineStore } from 'pinia'
import { store } from '../index'
import { api, type Principal } from '@/api/xianyu'
import { useTagsViewStore } from './tagsView'

export const useSessionStore = defineStore('xianyu-session', {
  state: () => ({ principal: undefined as Principal | undefined, accountId: '' }),
  getters: {
    accounts: state => state.principal?.accounts || [],
    account: state => state.principal?.accounts.find(a => a.id === state.accountId)
  },
  actions: {
    apply(principal: Principal) {
      this.principal = principal
      const previous = sessionStorage.getItem('xianyu-account')
      this.setAccount(principal.accounts.some(a => a.id === previous) ? previous! : principal.accounts[0]?.id || '')
    },
    setAccount(id: string) {
      this.accountId = id
      if (id) sessionStorage.setItem('xianyu-account', id)
      else sessionStorage.removeItem('xianyu-account')
    },
    async load() {
      try { this.apply(await api<Principal>('/auth/me')); return true }
      catch { this.principal = undefined; this.setAccount(''); return false }
    },
    async signIn(username: string, password: string) {
      this.apply(await api<Principal>('/auth/login', { username, password }))
    },
    async logout() {
      await api('/auth/logout', {})
      useTagsViewStore().delAllViews()
      this.principal = undefined
      this.setAccount('')
    },
    can(permission: string) { return Boolean(this.principal?.permissions.includes(permission)) }
  }
})
export const useSessionStoreWithOut = () => useSessionStore(store)
