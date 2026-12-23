<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, displayTime, notifyError, usePolling, type Item, type ItemSyncStatus } from '@/api/xianyu'
import { useSessionStore } from '@/store/modules/session'
import './common.css'
const session=useSessionStore()
const { data, error, loading, refresh } = usePolling<Item[]>('/items', 0)
const { data: syncStatus, refresh: refreshSync } = usePolling<ItemSyncStatus>('/items/sync-status', 2000)
const keyword = ref('')
const itemId = ref('')
const updating = ref(false)
const starting = ref(false)
const scope = ref('all')
const dialog = ref(false)
const editing = ref<Item>()
const selected = ref<Item[]>([])
const bulkBusy = ref(false)
const table = ref()
const filtered = computed(() => (data.value || []).filter(i => `${i.title} ${i.item_id}`.includes(keyword.value) && (scope.value === 'all' || (scope.value === 'listed' ? i.listed : !i.listed))))
const listedCount = computed(() => (data.value || []).filter(i => i.listed).length)
const syncing = computed(() => starting.value || syncStatus.value?.state === 'running')
watch(() => syncStatus.value?.finished_at, (finished, previous) => { if (finished && finished !== previous) refresh() })
async function syncAll() {
  starting.value = true
  try { await api('/items/sync-all', {}); await refreshSync(); ElMessage.success('已开始同步账号商品列表') }
  catch (e) { notifyError(e) } finally { starting.value = false }
}
async function fetchItem(value = itemId.value) {
  if (!session.can('items.write') || syncing.value || !value.trim()) return
  updating.value = true
  try { await api('/items/refresh', { item_id: value }); if (value === itemId.value) itemId.value = ''; await refresh(); ElMessage.success('商品详情已同步') }
  catch (e) { notifyError(e) } finally { updating.value = false }
}
function edit(row: Item) { editing.value = { ...row }; dialog.value = true }
async function bulkAction(action: 'enable' | 'pause' | 'delete') {
  if (!selected.value.length || bulkBusy.value || !session.can('items.write')) return
  const ids = selected.value.map(item => item.item_id)
  if (ids.length > 500) { ElMessage.warning('每次最多选择 500 个商品'); return }
  if (action === 'delete') {
    try {
      await ElMessageBox.confirm(`将删除选中的 ${ids.length} 条本地商品缓存。闲鱼线上商品不会删除，重新同步后可恢复，回复规则会保留。`, '删除本地缓存', { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' })
    } catch { return }
  }
  bulkBusy.value = true
  try {
    await api('/items/bulk', { item_ids: ids, action })
    table.value?.clearSelection()
    selected.value = []
    await refresh()
    ElMessage.success(action === 'delete' ? '本地缓存已删除' : action === 'enable' ? '自动回复已开启' : '自动回复已暂停')
  } catch (e) { notifyError(e) } finally { bulkBusy.value = false }
}
async function save() {
  if (!editing.value) return
  try { await api('/items/settings', { item_id: editing.value.item_id, auto_reply: editing.value.auto_reply, min_price: editing.value.min_price }); dialog.value = false; await refresh(); ElMessage.success('商品规则已保存') }
  catch (e) { notifyError(e) }
}
</script>
<template><main class="admin-page"><div class="page-heading"><div><h1>商品管理</h1><p>同步当前闲鱼账号的发布商品，管理自动回复与议价底线</p></div><div><el-button :loading="loading" @click="refresh(); refreshSync()">刷新列表</el-button><el-button v-if="session.can('items.write')" type="primary" :loading="syncing" :disabled="!session.accountId || updating" @click="syncAll">同步全部已发布商品</el-button></div></div>
  <el-alert v-if="error" :title="error" type="error" class="panel" :closable="false" />
  <el-alert v-if="syncStatus && syncStatus.state !== 'idle'" :title="syncStatus.message" :description="`已处理 ${syncStatus.pages} 页 · ${syncStatus.count} 个商品`" :type="syncStatus.state === 'failed' ? 'warning' : syncStatus.state === 'success' ? 'success' : 'info'" class="panel" :closable="false" />
  <el-card shadow="never" class="panel"><div class="toolbar"><el-radio-group v-model="scope"><el-radio-button label="all">全部 ({{ data?.length || 0 }})</el-radio-button><el-radio-button label="listed">已发布 ({{ listedCount }})</el-radio-button><el-radio-button label="cached">其他缓存</el-radio-button></el-radio-group><el-input v-model="keyword" placeholder="搜索商品标题或 ID" clearable style="max-width:250px" /><div class="spacer" /><el-input v-model="itemId" placeholder="商品 ID 或完整链接" clearable style="max-width:230px" @keyup.enter="fetchItem()" /><el-button v-if="session.can('items.write')" :loading="updating" :disabled="!itemId.trim() || syncing" @click="fetchItem()">同步单个详情</el-button></div>
    <div class="muted" style="font-size:12px;margin-bottom:13px">批量同步获取发布列表的标题、价格和状态。商品详情、规格和库存可按需单独同步。</div>
    <div v-if="session.can('items.write')" class="toolbar">
      <span class="muted">已选择 {{ selected.length }} 个商品</span>
      <el-button type="success" :disabled="!selected.length || bulkBusy" @click="bulkAction('enable')">批量开启自动回复</el-button>
      <el-button :disabled="!selected.length || bulkBusy" @click="bulkAction('pause')">批量暂停自动回复</el-button>
      <el-button type="danger" :disabled="!selected.length || bulkBusy" @click="bulkAction('delete')">批量删除缓存</el-button>
    </div>
    <el-table ref="table" :data="filtered" @selection-change="selected = $event" empty-text="暂无商品，点击右上角同步全部已发布商品"><el-table-column v-if="session.can('items.write')" type="selection" width="48" /> <el-table-column label="商品" min-width="230"><template #default="{ row }"><div class="item-title">{{ row.title || '未命名商品' }}</div><small class="muted">{{ row.item_id }}</small></template></el-table-column><el-table-column label="商品来源" width="112"><template #default="{ row }"><el-tag :type="row.listed ? 'success' : 'info'">{{ row.listed ? '已发布' : '缓存' }}</el-tag></template></el-table-column><el-table-column label="标价" width="98"><template #default="{ row }">{{ row.price == null ? '—' : `¥${row.price}` }}</template></el-table-column><el-table-column label="库存" width="85"><template #default="{ row }">{{ row.stock ?? '未获取' }}</template></el-table-column><el-table-column label="最低售价" width="105"><template #default="{ row }">{{ row.min_price == null ? '未设置' : `¥${row.min_price}` }}</template></el-table-column><el-table-column label="自动回复" width="105"><template #default="{ row }"><el-tag :type="row.auto_reply ? 'success' : 'info'">{{ row.auto_reply ? '开启' : '暂停' }}</el-tag></template></el-table-column><el-table-column label="详情" width="110"><template #default="{ row }"><el-tag :type="row.detail_complete ? 'success' : 'warning'" effect="plain">{{ row.detail_complete ? '已获取' : '列表信息' }}</el-tag></template></el-table-column><el-table-column label="同步时间" min-width="162"><template #default="{ row }">{{ displayTime(row.last_updated) }}</template></el-table-column><el-table-column label="操作" width="148" fixed="right"><template #default="{ row }"><el-button v-if="session.can('items.write')" link type="primary" :disabled="updating || syncing" @click="fetchItem(row.item_id)">同步详情</el-button><el-button v-if="session.can('items.write')" link type="primary" @click="edit(row)">设置</el-button></template></el-table-column></el-table>
  </el-card>
  <el-dialog v-model="dialog" title="商品回复规则" width="480px"><el-form v-if="editing" label-width="100px"><el-form-item label="商品">{{ editing.title || editing.item_id }}</el-form-item><el-form-item label="自动回复"><el-switch v-model="editing.auto_reply" /></el-form-item><el-form-item label="最低售价"><el-input-number :model-value="editing.min_price ?? undefined" :min="0" :precision="2" @update:model-value="editing.min_price = $event ?? null" /><el-button link style="margin-left:8px" @click="editing.min_price = null">清除</el-button><div class="muted" style="font-size:12px;line-height:1.5;margin-top:7px">议价回复会结合此价格生成，并检查数字报价。</div></el-form-item></el-form><template #footer><el-button @click="dialog=false">取消</el-button><el-button type="primary" @click="save">保存规则</el-button></template></el-dialog>
</main></template>
<style scoped>.spacer{flex:1}.item-title{font-weight:600;line-height:1.65}</style>
