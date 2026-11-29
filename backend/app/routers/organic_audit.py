"""有机外审取证接口：认证档案导出底稿、发运合规凭证、补交与重下。

固定路径必须排在通用资源路由 /api/{module} 之前注册，否则会被动态路径抢匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.services import organic_audit

router = APIRouter(prefix="/api/organic_audit", tags=["有机外审取证"])


class BatchPayload(BaseModel):
    shipment_ids: list[int] = Field(default_factory=list)
    client_name: str = "外审机构"
    auditor: str = "外审员"


class AuditActionPayload(BaseModel):
    action: str
    remark: str | None = None


def _csv_response(text: str, filename: str) -> StreamingResponse:
    return StreamingResponse(
        iter([text]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _require_batch(batch_id: int) -> dict[str, Any]:
    batch = organic_audit.get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"审核批次 {batch_id} 不存在")
    return batch


@router.get("/candidates")
def candidates() -> dict[str, Any]:
    """可选发运单：只带资格字段，不带外场客户资料。"""
    return {"items": organic_audit.candidate_shipments()}


@router.get("/certificates")
def certificates() -> dict[str, Any]:
    """认证档案侧视图，含待确认的更正版本。"""
    return {"items": organic_audit.certificate_archive()}


@router.get("/batches")
def batches() -> dict[str, Any]:
    return {"items": [organic_audit.batch_snapshot(item) for item in organic_audit.list_batches()]}


@router.post("/batches")
def create_batch(payload: BatchPayload) -> dict[str, Any]:
    batch, message = organic_audit.create_batch(
        shipment_ids=payload.shipment_ids,
        client_name=payload.client_name,
        auditor=payload.auditor,
    )
    if batch is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": f"审核批次 {batch['审核批次']} 已建立", "entry": organic_audit.batch_detail(batch)}


@router.get("/batches/{batch_id}")
def batch_detail(batch_id: int) -> dict[str, Any]:
    return organic_audit.batch_detail(_require_batch(batch_id))


@router.post("/batches/{batch_id}/actions")
def run_audit_action(batch_id: int, payload: AuditActionPayload) -> dict[str, Any]:
    action = payload.action.strip()
    if action == "提交送审":
        batch, message = organic_audit.submit_batch(batch_id)
    elif action == "补交外审":
        batch, message = organic_audit.supplement_batch(batch_id)
    elif action == "预检送审":
        batch, message = organic_audit.prepare_submission(batch_id)
    else:
        raise HTTPException(status_code=400, detail=f"动作「{action}」不属于有机外审可执行范围")
    return {
        "ok": batch is not None,
        "message": message,
        "entry": organic_audit.batch_detail(batch) if batch is not None else None,
    }


@router.get("/batches/{batch_id}/export")
def export_working_paper(batch_id: int) -> StreamingResponse:
    """导出审核底稿：只含被选定审核批次的发运单和所需资格字段。"""
    batch = _require_batch(batch_id)
    return _csv_response(
        organic_audit.working_paper_csv(batch),
        f"organic_audit_{batch['审核批次']}_{batch['底稿版本']}.csv",
    )


@router.get("/batches/{batch_id}/supplement")
def export_supplement(batch_id: int) -> StreamingResponse:
    batch = _require_batch(batch_id)
    return _csv_response(
        organic_audit.supplement_csv(batch),
        f"organic_audit_{batch['审核批次']}_补交.csv",
    )


@router.get("/vouchers")
def vouchers(batch_id: int | None = None, shipment_id: int | None = None) -> dict[str, Any]:
    if batch_id is not None:
        items = organic_audit.list_vouchers_for_batch(_require_batch(batch_id))
    elif shipment_id is not None:
        items = organic_audit.list_vouchers_for_shipment(shipment_id)
    else:
        items = organic_audit.list_vouchers()
    return {"items": items}


@router.get("/vouchers/{voucher_id}")
def voucher_detail(voucher_id: int) -> dict[str, Any]:
    voucher = organic_audit.get_voucher(voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"发运合规凭证 {voucher_id} 不存在")
    return voucher


@router.get("/vouchers/{voucher_id}/download")
def download_voucher(voucher_id: int) -> StreamingResponse:
    """重新下载已发出的凭证：沿用发出时冻结的这版证据。"""
    voucher = organic_audit.get_voucher(voucher_id)
    if voucher is None:
        raise HTTPException(status_code=404, detail=f"发运合规凭证 {voucher_id} 不存在")
    return _csv_response(
        organic_audit.voucher_csv(voucher),
        f"{voucher['凭证编号']}_{voucher['底稿版本']}.csv",
    )
