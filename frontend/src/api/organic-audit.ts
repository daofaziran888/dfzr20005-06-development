/** 有机外审取证接口：底稿、凭证、补交与重下。 */
import { request } from './client'

export type AuditField = {
  [field: string]: string | number | boolean
}

export type CandidateShipment = {
  id: number
  发运单号: string
  货批编号: string
  关联蜂场: number | string
  发运日期: string
  发运状态: string
  关联产品: string
  认证版本: string
  有效期限: string
  资格结论: string
  证据状态: string
  证据事项: string
}

export type WorkingPaperRow = {
  底稿版本: string
  凭证编号: string
  发运单号: string
  货批编号: string
  关联蜂场: number | string
  发运日期: string
  关联产品: string
  认证档案号: string
  认证登记编号: string
  认证版本: string
  取证日期: string
  有效期限: string
  资格结论: string
  证据状态: string
  证据事项: string
  证据来源: string
}

export type Voucher = {
  id: number
  凭证编号: string
  审核批次: string
  底稿版本: string
  凭证类型: string
  前次凭证: string
  前次证据: string
  发运单号: string
  货批编号: string
  关联产品: string
  认证登记编号: string
  认证版本: string
  取证日期: string
  有效期限: string
  资格结论: string
  证据状态: string
  证据事项: string
  证据指纹: string
}

export type AuditBatchSummary = {
  id: number
  审核批次: string
  外审客户: string
  外审员: string
  状态: string
  底稿版本: string
  底稿冻结: boolean
  已送审: boolean
  送审时间: string
  发运单数: number
  凭证数: number
  补交次数: number
  创建时间: string
  缺项说明: string
}

export type AuditBatch = AuditBatchSummary & {
  底稿行: WorkingPaperRow[]
  补交行: WorkingPaperRow[]
  凭证: Voucher[]
}

export type CertificateArchive = {
  认证档案号: string
  登记编号: string
  认证标准: string
  审核机构: string
  关联蜂场: number | string
  关联产品: string
  取证日期: string
  有效期限: string
  生效版本: string
  状态: string
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) throw new Error(`外审取证接口返回 ${response.status}`)
  return (await response.json()) as T
}

export async function loadCandidates(): Promise<CandidateShipment[]> {
  const payload = await fetchJson<{ items: CandidateShipment[] }>('/api/organic_audit/candidates')
  return payload.items
}

export async function loadCertificates(): Promise<CertificateArchive[]> {
  const payload = await fetchJson<{ items: CertificateArchive[] }>('/api/organic_audit/certificates')
  return payload.items
}

export async function loadBatches(): Promise<AuditBatchSummary[]> {
  const payload = await fetchJson<{ items: AuditBatchSummary[] }>('/api/organic_audit/batches')
  return payload.items
}

export async function loadBatch(id: number): Promise<AuditBatch> {
  return await fetchJson<AuditBatch>(`/api/organic_audit/batches/${id}`)
}

export async function createBatch(values: {
  shipment_ids: number[]
  client_name: string
  auditor: string
}): Promise<{ ok: boolean; message: string; entry?: AuditBatch }> {
  return await fetchJson('/api/organic_audit/batches', {
    method: 'POST',
    body: JSON.stringify(values),
  })
}

export async function runAuditAction(
  id: number,
  action: string,
): Promise<{ ok: boolean; message: string; entry?: AuditBatch | null }> {
  return await fetchJson(`/api/organic_audit/batches/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const response = await request(path)
  if (!response.ok) throw new Error('外审取证文件下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
