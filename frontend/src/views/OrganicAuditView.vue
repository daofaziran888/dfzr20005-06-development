<template>
  <section class="page organic-audit" data-testid="organic-audit">
    <header class="page-head">
      <div>
        <h2>有机外审取证</h2>
        <p class="page-desc">
          从有机认证档案挑货批出审核底稿，按实际发运出具合规凭证；补交可对照上次凭证，底稿截止前只能交一版。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="audit-refresh" type="button" @click="reloadAll">刷新</button>
        <button class="btn primary" data-testid="audit-new-batch" type="button" @click="openBuilder">
          新建审核批次
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" data-testid="audit-error">{{ errorMessage }}</p>
    <p v-if="notice" class="notice-text" data-testid="audit-notice">{{ notice }}</p>

    <div class="stat-row">
      <article v-for="item in summary" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <h3 class="section-title">审核批次</h3>
    <table class="data-table" data-testid="audit-batches">
      <thead>
        <tr>
          <th>审核批次</th><th>外审客户</th><th>状态</th><th>底稿版本</th>
          <th>发运单数</th><th>凭证数</th><th>补交次数</th><th>缺项说明</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="batch in batches"
          :key="batch.id"
          :data-testid="`audit-batch-${batch.id}`"
          :data-status="batch.状态"
        >
          <td>{{ batch.审核批次 }}</td>
          <td>{{ batch.外审客户 }}</td>
          <td>{{ batch.状态 }}</td>
          <td>{{ batch.底稿版本 }}</td>
          <td>{{ batch.发运单数 }}</td>
          <td>{{ batch.凭证数 }}</td>
          <td>{{ batch.补交次数 }}</td>
          <td class="muted-cell">{{ batch.缺项说明 || '—' }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`audit-open-${batch.id}`" @click="openBatch(batch.id)">
              查看底稿
            </button>
            <button
              v-if="!batch.已送审 && batch.发运单数 > 0"
              class="link"
              type="button"
              :data-testid="`audit-submit-${batch.id}`"
              @click="act(batch.id, '提交送审')"
            >
              {{ batch.状态 === '送审失败' ? '重新送审' : '提交送审' }}
            </button>
            <button
              v-if="batch.已送审 && batch.状态 === '待补材料'"
              class="link"
              type="button"
              :data-testid="`audit-supplement-${batch.id}`"
              @click="act(batch.id, '补交外审')"
            >
              补交外审
            </button>
            <span v-if="batch.状态 === '送审失败'" class="muted-cell">送审失败，可改材料后重试</span>
          </td>
        </tr>
        <tr v-if="!batches.length">
          <td colspan="9" class="empty-state">暂无审核批次，先新建并在下方挑选发运单。</td>
        </tr>
      </tbody>
    </table>

    <div v-if="detail" class="audit-detail" data-testid="audit-detail">
      <div class="detail-head">
        <h3 class="section-title">底稿 {{ detail.审核批次 }} · {{ detail.底稿版本 }}</h3>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="audit-export-paper" @click="exportPaper(detail.id)">
            导出审核底稿
          </button>
          <button
            v-if="detail.已送审"
            class="btn"
            type="button"
            data-testid="audit-export-supplement"
            @click="exportSupplement(detail.id)"
          >
            导出补交材料
          </button>
        </div>
      </div>
      <p class="page-desc">
        状态：{{ detail.状态 }}｜底稿{{ detail.底稿冻结 ? '已冻结' : '未冻结' }}｜
        {{ detail.已送审 ? `送审于 ${detail.送审时间}` : '尚未送审' }}
      </p>

      <table class="data-table" data-testid="audit-working-paper">
        <thead>
          <tr>
            <th>发运单号</th><th>货批编号</th><th>发运日期</th><th>关联产品</th>
            <th>认证登记编号</th><th>认证版本</th><th>取证日期</th><th>有效期限</th>
            <th>资格结论</th><th>证据状态</th><th>凭证编号</th><th>证据事项</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in detail.底稿行"
            :key="row.发运单号"
            :data-testid="`audit-paper-${row.发运单号}`"
            :data-status="row.资格结论"
          >
            <td>{{ row.发运单号 }}</td>
            <td>{{ row.货批编号 }}</td>
            <td>{{ row.发运日期 }}</td>
            <td>{{ row.关联产品 }}</td>
            <td>{{ row.认证登记编号 || '—' }}</td>
            <td>{{ row.认证版本 || '—' }}</td>
            <td>{{ row.取证日期 || '—' }}</td>
            <td>{{ row.有效期限 || '—' }}</td>
            <td><span class="badge" :data-state="row.证据状态">{{ row.资格结论 }}</span></td>
            <td>{{ row.证据状态 }}</td>
            <td>{{ row.凭证编号 || '—' }}</td>
            <td class="muted-cell">{{ row.证据事项 }}</td>
          </tr>
        </tbody>
      </table>

      <h3 v-if="detail.补交行.length" class="section-title">补交材料（不改已交底稿）</h3>
      <table v-if="detail.补交行.length" class="data-table" data-testid="audit-supplement-rows">
        <thead>
          <tr>
            <th>货批编号</th><th>资格结论</th><th>认证登记编号</th><th>认证版本</th>
            <th>有效期限</th><th>凭证编号</th><th>证据来源</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in detail.补交行" :key="`sup-${row.货批编号}`">
            <td>{{ row.货批编号 }}</td>
            <td>{{ row.资格结论 }}</td>
            <td>{{ row.认证登记编号 }}</td>
            <td>{{ row.认证版本 }}</td>
            <td>{{ row.有效期限 }}</td>
            <td>{{ row.凭证编号 }}</td>
            <td class="muted-cell">{{ row.证据来源 }}</td>
          </tr>
        </tbody>
      </table>

      <h3 v-if="detail.凭证.length" class="section-title">已发出的发运合规凭证</h3>
      <table v-if="detail.凭证.length" class="data-table" data-testid="audit-vouchers">
        <thead>
          <tr>
            <th>凭证编号</th><th>类型</th><th>发运单号</th><th>认证版本</th><th>有效期限</th>
            <th>资格结论</th><th>前次凭证</th><th>前次证据</th><th>证据指纹</th><th>下载</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="voucher in detail.凭证" :key="voucher.凭证编号" :data-testid="`audit-voucher-${voucher.凭证编号}`">
            <td>{{ voucher.凭证编号 }}</td>
            <td>{{ voucher.凭证类型 }}</td>
            <td>{{ voucher.发运单号 }}</td>
            <td>{{ voucher.认证版本 }}</td>
            <td>{{ voucher.有效期限 }}</td>
            <td>{{ voucher.资格结论 }}</td>
            <td>{{ voucher.前次凭证 || '—' }}</td>
            <td class="muted-cell">{{ voucher.前次证据 || '—' }}</td>
            <td class="mono-cell">{{ voucher.证据指纹 }}</td>
            <td>
              <button class="link" type="button" @click="downloadVoucher(voucher)">重新下载</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">可选发运单（不含客户资料）</h3>
    <table class="data-table" data-testid="audit-candidates">
      <thead>
        <tr>
          <th>选择</th><th>发运单号</th><th>货批编号</th><th>关联蜂场</th><th>发运日期</th>
          <th>发运状态</th><th>关联产品</th><th>认证版本</th><th>有效期限</th><th>资格结论</th><th>证据事项</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in candidates" :key="row.id" :data-testid="`audit-candidate-${row.id}`">
          <td>
            <input v-model="selectedIds" type="checkbox" :value="row.id" />
          </td>
          <td>{{ row.发运单号 }}</td>
          <td>{{ row.货批编号 }}</td>
          <td>{{ row.关联蜂场 }}</td>
          <td>{{ row.发运日期 }}</td>
          <td>{{ row.发运状态 }}</td>
          <td>{{ row.关联产品 }}</td>
          <td>{{ row.认证版本 || '—' }}</td>
          <td>{{ row.有效期限 || '—' }}</td>
          <td><span class="badge" :data-state="row.证据状态">{{ row.资格结论 }}</span></td>
          <td class="muted-cell">{{ row.证据事项 }}</td>
        </tr>
        <tr v-if="!candidates.length">
          <td colspan="11" class="empty-state">暂无发运单</td>
        </tr>
      </tbody>
    </table>

    <div v-if="builderOpen" class="modal-backdrop" data-testid="audit-builder">
      <form class="modal" @submit.prevent="submitBuilder">
        <h3>新建审核批次</h3>
        <p class="page-desc">已选 {{ selectedIds.length }} 张发运单；导出底稿只带这些货批及资格字段。</p>
        <label class="create-field">
          <span>外审客户</span>
          <input v-model="builderClient" data-testid="audit-client" required />
        </label>
        <label class="create-field">
          <span>外审员</span>
          <input v-model="builderAuditor" data-testid="audit-auditor" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="builderOpen = false">取消</button>
          <button class="btn primary" type="submit" data-testid="audit-create" :disabled="!selectedIds.length">
            建立审核批次
          </button>
        </div>
      </form>
    </div>

    <h3 class="section-title">认证档案</h3>
    <table class="data-table" data-testid="audit-certificates">
      <thead>
        <tr>
          <th>登记编号</th><th>关联蜂场</th><th>关联产品</th><th>取证日期</th>
          <th>有效期限</th><th>生效版本</th><th>状态</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="cert in certificates" :key="cert.认证档案号" :data-status="cert.状态">
          <td>{{ cert.登记编号 }}</td>
          <td>{{ cert.关联蜂场 }}</td>
          <td>{{ cert.关联产品 }}</td>
          <td>{{ cert.取证日期 }}</td>
          <td>{{ cert.有效期限 }}</td>
          <td>{{ cert.生效版本 }}</td>
          <td>{{ cert.状态 }}</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createBatch,
  downloadFile,
  loadBatch,
  loadBatches,
  loadCandidates,
  loadCertificates,
  runAuditAction,
  type AuditBatch,
  type AuditBatchSummary,
  type CandidateShipment,
  type CertificateArchive,
  type Voucher,
} from '@/api/organic-audit'

const batches = ref<AuditBatchSummary[]>([])
const detail = ref<AuditBatch | null>(null)
const candidates = ref<CandidateShipment[]>([])
const certificates = ref<CertificateArchive[]>([])
const selectedIds = ref<number[]>([])
const builderOpen = ref(false)
const builderClient = ref('外审认证机构')
const builderAuditor = ref('外审员')
const errorMessage = ref('')
const notice = ref('')

const summary = computed(() => {
  const pending = batches.value.filter((item) => item.状态 === '待补材料').length
  const submitted = batches.value.filter((item) => item.已送审).length
  const vouchers = batches.value.reduce((sum, item) => sum + item.凭证数, 0)
  return [
    { label: '审核批次', value: batches.value.length },
    { label: '已送审批次', value: submitted },
    { label: '待补材料批次', value: pending },
    { label: '已出凭证', value: vouchers },
  ]
})

function fail(error: unknown, fallback: string) {
  errorMessage.value = error instanceof Error ? error.message : fallback
}

function openBuilder() {
  builderOpen.value = true
  errorMessage.value = ''
  notice.value = ''
}

function openBatch(id: number) {
  errorMessage.value = ''
  void loadBatch(id)
    .then((batch) => {
      detail.value = batch
    })
    .catch((error) => fail(error, '底稿读取失败'))
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const [batchList, candidateList, certList] = await Promise.all([
      loadBatches(),
      loadCandidates(),
      loadCertificates(),
    ])
    batches.value = batchList
    candidates.value = candidateList
    certificates.value = certList
    if (detail.value) {
      detail.value = await loadBatch(detail.value.id)
    }
  } catch (error) {
    fail(error, '外审取证数据读取失败')
  }
}

async function submitBuilder() {
  if (builderOpen.value === false) return
  errorMessage.value = ''
  try {
    const result = await createBatch({
      shipment_ids: selectedIds.value,
      client_name: builderClient.value,
      auditor: builderAuditor.value,
    })
    if (!result.ok) throw new Error(result.message)
    builderOpen.value = false
    selectedIds.value = []
    notice.value = result.message
    await reloadAll()
    if (result.entry) detail.value = await loadBatch(result.entry.id)
  } catch (error) {
    fail(error, '建立审核批次失败')
  }
}

async function act(id: number, action: string) {
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await runAuditAction(id, action)
    if (!result.ok) {
      notice.value = `未完成：${result.message}`
    } else {
      notice.value = result.message
      if (result.entry) detail.value = result.entry
    }
    await reloadAll()
  } catch (error) {
    fail(error, '外审动作执行失败')
  }
}

async function exportPaper(id: number) {
  errorMessage.value = ''
  try {
    const batch = detail.value?.id === id ? detail.value : await loadBatch(id)
    await downloadFile(
      `/api/organic_audit/batches/${id}/export`,
      `organic_audit_${batch.审核批次}_${batch.底稿版本}.csv`,
    )
  } catch (error) {
    fail(error, '审核底稿导出失败')
  }
}

async function exportSupplement(id: number) {
  errorMessage.value = ''
  try {
    const batch = detail.value?.id === id ? detail.value : await loadBatch(id)
    await downloadFile(
      `/api/organic_audit/batches/${id}/supplement`,
      `organic_audit_${batch.审核批次}_补交.csv`,
    )
  } catch (error) {
    fail(error, '补交材料导出失败')
  }
}

async function downloadVoucher(voucher: Voucher) {
  errorMessage.value = ''
  try {
    await downloadFile(
      `/api/organic_audit/vouchers/${voucher.id}/download`,
      `${voucher.凭证编号}_${voucher.底稿版本}.csv`,
    )
  } catch (error) {
    fail(error, '凭证重新下载失败')
  }
}

onMounted(reloadAll)
</script>
