"""有机外审取证服务：从认证档案出底稿、按实际发运出具发运合规凭证。

业务边界：
- 审核批次从发运单中挑选货批；底稿只带被选中的发运单及所需资格字段。
- 每张发运单按“发运当天”判断资格，引用当天适用的认证版本与有效日期。
- 某货批已有更新版认证仍在待确认时，该货批停在“等待证书确认”，不另出凭证。
- 底稿首次成功送审后冻结：截止前只能交一版；补交只追加凭证，不改已交底稿。
- 凭证发出后冻结证据指纹；重新下载、送审失败后重试都沿用同一份证据。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime
from typing import Any

from app.store import store
from app.services.cert_organic import CertOrganicService

WORKING_PAPER_FIELDS = [
    "底稿版本", "凭证编号", "发运单号", "货批编号", "关联蜂场", "发运日期",
    "关联产品", "认证档案号", "认证登记编号", "认证版本", "取证日期", "有效期限",
    "资格结论", "证据状态", "证据事项", "证据来源",
]

VOUCHER_FIELDS = [
    "凭证编号", "审核批次", "底稿版本", "凭证类型", "前次凭证", "前次证据", "发运单号",
    "货批编号", "关联蜂场", "发运日期", "关联产品", "认证档案号", "认证登记编号",
    "认证版本", "取证日期", "有效期限", "资格结论", "证据状态", "证据事项",
    "证据来源", "生成时间", "证据指纹",
]

BATCH_STATUSES = ["草稿", "送审失败", "已送审", "待补材料", "已补交"]

_INTERNAL_FIELDS = ["_shipment_id"]

_STATE: dict[str, Any] = {
    "batches": {},
    "vouchers": {},
    "next_batch_id": 1,
    "next_voucher_id": 1,
}


def reset_state() -> None:
    """清空外审取证状态；测试或重新演示时使用。"""
    _STATE["batches"] = {}
    _STATE["vouchers"] = {}
    _STATE["next_batch_id"] = 1
    _STATE["next_voucher_id"] = 1


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_date(value: Any) -> date | None:
    try:
        return datetime.strptime(_text(value), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _version_key(value: Any) -> tuple[int, ...]:
    """把 V1.0 / V1.1 这类版本号变成可比较的数字元组。"""
    numbers = re.findall(r"[0-9]+", _text(value))
    return tuple(int(item) for item in numbers) or (0,)


def _safe_cell(value: Any) -> Any:
    text = value if value is not None else ""
    if isinstance(text, str) and text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _csv_text(header: list[str], rows: list[dict[str, Any]]) -> str:
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_safe_cell(row.get(field, "")) for field in header])
    return output.getvalue()


def _fingerprint(row: dict[str, Any]) -> str:
    """冻结一张凭证引用的发运与认证证据；重下、重试时据此核对证据未被改写。"""
    payload = {
        field: row.get(field)
        for field in (
            "凭证编号", "发运单号", "货批编号", "关联蜂场", "发运日期", "关联产品",
            "认证档案号", "认证登记编号", "认证版本", "取证日期", "有效期限", "资格结论",
        )
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _lot_no(shipment: dict[str, Any]) -> str:
    """货批编号优先取溯源批次，其次退到发运登记编号。"""
    warehouse_id = _as_int(shipment.get("关联仓储记录"))
    warehouse = store.find("warehouse_honey", warehouse_id) if warehouse_id is not None else None
    if warehouse:
        fill_id = _as_int(warehouse.get("关联灌装批次"))
        trace = next(
            (item for item in store.rows("trace_honey") if _as_int(item.get("关联灌装")) == fill_id),
            None,
        )
        if trace and _text(trace.get("溯源编号")):
            return _text(trace.get("溯源编号"))
    return _text(shipment.get("登记编号")) or f"SHIP-{shipment.get('id')}"


def _resolve_product(shipment: dict[str, Any]) -> str:
    """沿仓储→灌装→标签解析该货批的认证产品名称。"""
    warehouse_id = _as_int(shipment.get("关联仓储记录"))
    warehouse = store.find("warehouse_honey", warehouse_id) if warehouse_id is not None else None
    if not warehouse:
        return ""
    fill_id = _as_int(warehouse.get("关联灌装批次"))
    label = next(
        (item for item in store.rows("label_design") if _as_int(item.get("关联灌装批次")) == fill_id),
        None,
    )
    return _text(label.get("产品名称")) if label else ""


def _base_row(shipment: dict[str, Any]) -> dict[str, Any]:
    shipment_no = _text(shipment.get("登记编号")) or f"SHIP-{shipment.get('id')}"
    apiary_id = _as_int(shipment.get("关联蜂场"))
    return {
        "_shipment_id": int(shipment.get("id")),
        "发运单号": shipment_no,
        "货批编号": _lot_no(shipment),
        "关联蜂场": apiary_id if apiary_id is not None else "",
        "发运日期": _text(shipment.get("发运日期")),
        "关联产品": _resolve_product(shipment),
        "认证档案号": "",
        "认证登记编号": "",
        "认证版本": "",
        "取证日期": "",
        "有效期限": "",
        "资格结论": "资格缺项",
        "证据状态": "缺项",
        "证据事项": "",
        "证据来源": "认证档案 cert_organic",
    }


def _requirement_row(shipment: dict[str, Any]) -> dict[str, Any]:
    """按发运当天取该货批适用的认证版本，并给出资格结论。

    与发运确认走同一处认证口径：取证日期不晚于发运日期、有效期限覆盖发运
    日期才算当日适用；更晚的更正版仍在待确认时，停在等待证书确认，不擅自
    改用未生效版本。未实际发运、又无待确认更正版的单记为未发运。
    """
    row = _base_row(shipment)
    apiary_id = _as_int(shipment.get("关联蜂场"))
    ship_date = _parse_date(shipment.get("发运日期"))
    product = row["关联产品"]
    cert_svc = CertOrganicService()

    cert, reason = cert_svc.effective_cert(
        apiary_id or 0, product or None, ship_date or date.today())

    if reason.startswith("更正版证书"):
        corrections = [
            cert for cert in store.find_by_field("cert_organic", "关联蜂场", str(apiary_id))
            if cert.get("status") == "待确认" and _text(cert.get("关联产品")) == product
        ]
        if corrections:
            correction = max(corrections, key=lambda item: _version_key(item.get("生效版本")))
            row.update({
                "认证档案号": f"cert_organic#{correction.get('id')}",
                "认证登记编号": _text(correction.get("登记编号")),
                "认证版本": _text(correction.get("生效版本")),
                "取证日期": _text(correction.get("取证日期")),
                "有效期限": _text(correction.get("有效期限")),
            })
        row.update({
            "资格结论": "等待证书确认",
            "证据状态": "缺项",
            "证据事项": reason,
            "证据来源": "有机认证 cert_organic（待确认）",
        })
        if shipment.get("status") != "已确认":
            row["证据事项"] += "；发运单本身也尚未确认发运"
        return row

    if shipment.get("status") != "已确认":
        row["资格结论"] = "未发运"
        row["证据状态"] = "缺项"
        row["证据事项"] = "发运单尚未确认发运，暂无实际发运可取证"
        row["证据来源"] = "发运交付 shipment_honey"
        return row

    if ship_date is None:
        row["证据事项"] = "发运日期缺失或格式无法解析"
        return row

    if cert is not None:
        row.update({
            "认证档案号": f"cert_organic#{cert.get('id')}",
            "认证登记编号": _text(cert.get("登记编号")),
            "认证版本": _text(cert.get("生效版本")),
            "取证日期": _text(cert.get("取证日期")),
            "有效期限": _text(cert.get("有效期限")),
            "资格结论": "资格有效",
            "证据状态": "齐备",
            "证据事项": reason,
        })
        return row

    if "已过有效期" in reason:
        row["资格结论"] = "资格过期"
        row["证据状态"] = "过期"
        expired = [
            cert for cert in store.find_by_field("cert_organic", "关联蜂场", str(apiary_id))
            if cert.get("status") == "已确认" and _text(cert.get("关联产品")) == product
            and (_parse_date(cert.get("有效期限")) or date.max) < ship_date
        ]
        if expired:
            chosen = max(expired, key=lambda item: _version_key(item.get("生效版本")))
            row.update({
                "认证档案号": f"cert_organic#{chosen.get('id')}",
                "认证登记编号": _text(chosen.get("登记编号")),
                "认证版本": _text(chosen.get("生效版本")),
                "取证日期": _text(chosen.get("取证日期")),
                "有效期限": _text(chosen.get("有效期限")),
            })
        row["证据事项"] = reason
        return row

    row["证据事项"] = reason
    return row


def _working_paper_rows(batch: dict[str, Any]) -> list[dict[str, Any]]:
    """底稿行冻结在送审时的证据；补交不改这些行。"""
    paper_version = _text(batch.get("底稿版本"))
    rows = []
    for requirement in batch.get("取证要求", []):
        row = {key: value for key, value in requirement.items() if key not in _INTERNAL_FIELDS}
        row["底稿版本"] = paper_version
        row["凭证编号"] = _voucher_for_lot(batch, row["货批编号"], kind="发运合规凭证")
        rows.append(row)
    return rows


def _voucher_for_lot(batch: dict[str, Any], lot_no: str, *, kind: str | None = None) -> str:
    """该货批在本批次下最新一张符合条件的凭证编号。"""
    matches = [
        voucher for voucher in _STATE["vouchers"].values()
        if voucher["审核批次"] == batch["审核批次"]
        and voucher["货批编号"] == lot_no
        and (kind is None or voucher["凭证类型"] == kind)
    ]
    if not matches:
        return ""
    return max(matches, key=lambda voucher: voucher["id"])["凭证编号"]


def _effective_rows(batch: dict[str, Any]) -> list[dict[str, Any]]:
    """原底稿行叠加补交后的最新证据，用于状态判断，不用于重写底稿文件。"""
    supplements = batch.get("补交证据", {})
    rows = []
    for requirement in batch.get("取证要求", []):
        row = {key: value for key, value in requirement.items() if key not in _INTERNAL_FIELDS}
        row["底稿版本"] = batch["底稿版本"]
        update = supplements.get(row["货批编号"])
        if update:
            row.update({key: value for key, value in update.items() if key not in _INTERNAL_FIELDS})
        row["凭证编号"] = _voucher_for_lot(batch, row["货批编号"])
        rows.append(row)
    return rows


def _refresh_batch_state(batch: dict[str, Any]) -> None:
    if not batch.get("已送审"):
        # 送审失败后停在原位等着重试，不退回草稿掩盖事故。
        batch["状态"] = "送审失败" if batch.get("最近送审失败") else "草稿"
        if batch["状态"] == "草稿":
            batch.pop("缺项说明", None)
        return
    rows = _effective_rows(batch)
    gaps = [row for row in rows if row["证据状态"] != "齐备"]
    if gaps:
        batch["状态"] = "待补材料"
        batch["缺项说明"] = "待补材料：" + "、".join(
            f"{row['货批编号']}（{row['资格结论']}）" for row in gaps
        )
    elif batch.get("补交次数", 0) > 0:
        batch["状态"] = "已补交"
        batch.pop("缺项说明", None)
    else:
        batch["状态"] = "已送审"
        batch.pop("缺项说明", None)


def create_batch(*, shipment_ids: list[Any], client_name: str, auditor: str) -> tuple[dict[str, Any] | None, str]:
    """从发运单建立审核批次（草稿）。只带所选发运单，不带外场客户字段。"""
    ids = [_as_int(item) for item in shipment_ids]
    if not ids or any(item is None for item in ids):
        return None, "请至少选择一张发运单，且发运单号必须为整数"
    unique_ids = sorted({int(item) for item in ids})
    shipments: list[dict[str, Any]] = []
    for sid in unique_ids:
        shipment = store.find("shipment_honey", sid)
        if shipment is None:
            return None, f"发运单 {sid} 不存在或已归档"
        shipments.append(shipment)

    batch_id = _STATE["next_batch_id"]
    _STATE["next_batch_id"] += 1
    requirements = [_requirement_row(shipment) for shipment in shipments]
    batch = {
        "id": batch_id,
        "审核批次": f"AUD-{datetime.now():%Y%m%d}-{batch_id:03d}",
        "外审客户": client_name.strip() or "外审机构",
        "外审员": auditor.strip() or "外审员",
        "状态": "草稿",
        "底稿版本": "V1",
        "选定发运单": unique_ids,
        "取证要求": requirements,
        "底稿冻结": False,
        "已送审": False,
        "补交次数": 0,
        "补交证据": {},
        "凭证": [],
        "创建时间": _now(),
    }
    _STATE["batches"][batch_id] = batch
    return batch, ""


def get_batch(batch_id: int) -> dict[str, Any] | None:
    return _STATE["batches"].get(batch_id)


def list_batches() -> list[dict[str, Any]]:
    return sorted(_STATE["batches"].values(), key=lambda item: item["id"])


def _issue_voucher(
    batch: dict[str, Any], row: dict[str, Any], *, kind: str,
    previous_id: str | None, previous_evidence: str = "",
) -> tuple[dict[str, Any], str]:
    """按一行证据出具凭证；凭证发出后证据冻结，只能重下不能重算。"""
    voucher_id = _STATE["next_voucher_id"]
    _STATE["next_voucher_id"] += 1
    voucher = {
        "id": voucher_id,
        "凭证编号": f"VC-{datetime.now():%Y%m%d}-{voucher_id:04d}",
        "审核批次": batch["审核批次"],
        "底稿版本": batch["底稿版本"],
        "凭证类型": kind,
        "前次凭证": previous_id or "",
        "前次证据": previous_evidence,
        **{field: row.get(field, "") for field in WORKING_PAPER_FIELDS[2:]},
        "生成时间": _now(),
    }
    voucher["证据指纹"] = _fingerprint(voucher)
    _STATE["vouchers"][voucher_id] = voucher
    batch["凭证"].append(voucher["凭证编号"])
    _link_shipment(voucher, row)
    return voucher, f"已出具 {voucher['凭证编号']}"


def _previous_evidence_text(batch: dict[str, Any], lot_no: str) -> str:
    """取原底稿里该货批的证据摘要，供补交凭证对照上次。"""
    for requirement in batch.get("取证要求", []):
        if requirement.get("货批编号") == lot_no:
            return (
                f"{_text(requirement.get('资格结论'))}｜"
                f"档案 {_text(requirement.get('认证登记编号')) or '—'}｜"
                f"版本 {_text(requirement.get('认证版本')) or '—'}｜"
                f"有效期 {_text(requirement.get('有效期限')) or '—'}｜"
                f"{_text(requirement.get('证据事项'))}"
            )
    supplement = batch.get("补交证据", {}).get(lot_no)
    if supplement:
        return f"上次补交：{_text(supplement.get('证据事项'))}"
    return "无上次凭证"


def _link_shipment(voucher: dict[str, Any], row: dict[str, Any]) -> None:
    """把最新一张发运合规凭证回写到发运单，便于发运交付侧核对。"""
    shipment_id = _as_int(row.get("_shipment_id"))
    if shipment_id is None:
        shipment = next(
            (item for item in store.rows("shipment_honey")
             if (_text(item.get("登记编号")) or f"SHIP-{item.get('id')}") == row.get("发运单号")),
            None,
        )
        shipment_id = int(shipment["id"]) if shipment else None
    if shipment_id is None:
        return
    shipment = store.find("shipment_honey", shipment_id)
    if shipment is None:
        return
    shipment["外审凭证"] = voucher["凭证编号"]
    shipment["外审资格结论"] = voucher["资格结论"]
    shipment["外审认证版本"] = voucher["认证版本"]


def get_voucher(voucher_id: int) -> dict[str, Any] | None:
    return _STATE["vouchers"].get(voucher_id)


def list_vouchers_for_batch(batch: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        voucher for voucher in sorted(_STATE["vouchers"].values(), key=lambda item: item["id"])
        if voucher["审核批次"] == batch["审核批次"]
    ]


def list_vouchers_for_shipment(shipment_id: int) -> list[dict[str, Any]]:
    return [
        voucher for voucher in sorted(_STATE["vouchers"].values(), key=lambda item: item["id"])
        if _shipment_id_from_voucher(voucher) == shipment_id
    ]


def _shipment_id_from_voucher(voucher: dict[str, Any]) -> int | None:
    for shipment in store.rows("shipment_honey"):
        if (_text(shipment.get("登记编号")) or f"SHIP-{shipment.get('id')}") == voucher.get("发运单号"):
            return int(shipment["id"])
    return None


def submit_batch(batch_id: int) -> tuple[dict[str, Any] | None, str]:
    """外审截止前提交底稿：每个审核批次只能成功交一版。

    证据缺项或过期的货批照常入底稿但不发凭证，整批转入待补材料；若整版
    一张凭证都出不了则判为送审失败，停在原位等补材料后重试，重试不另起
    一版。一旦成功送出，底稿和已发凭证即冻结，截止前不能再交第二版。
    """
    batch = _STATE["batches"].get(batch_id)
    if batch is None:
        return None, f"审核批次 {batch_id} 不存在"
    if batch["已送审"]:
        return None, f"审核批次 {batch['审核批次']} 已交底稿 {batch['底稿版本']}，截止前只能交一版"

    if not batch["底稿冻结"]:
        batch["取证要求"] = _frozen_requirements(batch)

    papers = _working_paper_rows(batch)
    eligible = [row for row in papers if row["证据状态"] == "齐备"]
    blocked = [row for row in papers if row["证据状态"] != "齐备"]

    if not eligible:
        batch["最近送审失败"] = _now()
        batch["状态"] = "送审失败"
        batch["缺项说明"] = "送审失败，无可出具的合规凭证：" + "；".join(
            f"{row['货批编号']}（{row['资格结论']}）" for row in blocked
        )
        return None, "送审失败：本次底稿没有可出具的合规凭证，" + "；".join(
            f"{row['货批编号']}（{row['资格结论']}）" for row in blocked
        )

    for row in eligible:
        if _voucher_for_lot(batch, row["货批编号"], kind="发运合规凭证"):
            continue
        _issue_voucher(
            batch, row, kind="发运合规凭证", previous_id=None,
            previous_evidence="初次送审，无上次凭证",
        )

    batch["已送审"] = True
    batch["底稿冻结"] = True
    batch["送审时间"] = _now()
    _refresh_batch_state(batch)

    if blocked:
        return batch, (
            f"底稿 {batch['底稿版本']} 已送外审，{len(eligible)} 张发运单已出凭证；"
            f"{len(blocked)} 张进入待补材料：" + "、".join(row["货批编号"] for row in blocked)
        )
    return batch, f"底稿 {batch['底稿版本']} 已送外审，{len(eligible)} 张发运单已出凭证"


def prepare_submission(batch_id: int) -> tuple[dict[str, Any] | None, str]:
    """送审前预检：底稿冻结并列出可出凭证/待补材料，但不对外发出。"""
    batch = _STATE["batches"].get(batch_id)
    if batch is None:
        return None, f"审核批次 {batch_id} 不存在"
    if batch["已送审"]:
        return None, f"审核批次 {batch['审核批次']} 已交底稿 {batch['底稿版本']}，截止前只能交一版"
    batch["取证要求"] = _frozen_requirements(batch)
    batch["底稿冻结"] = True
    papers = _working_paper_rows(batch)
    eligible = [row for row in papers if row["证据状态"] == "齐备"]
    blocked = [row for row in papers if row["证据状态"] != "齐备"]
    batch["预检结果"] = {
        "可出凭证": [row["货批编号"] for row in eligible],
        "待补材料": [
            {"货批编号": row["货批编号"], "资格结论": row["资格结论"], "证据事项": row["证据事项"]}
            for row in blocked
        ],
    }
    if blocked:
        return batch, (
            f"底稿 {batch['底稿版本']} 已冻结，可出凭证 {len(eligible)} 张；"
            f"待补材料 {len(blocked)} 张：" + "、".join(
                f"{row['货批编号']}（{row['资格结论']}）" for row in blocked
            )
        )
    return batch, f"底稿 {batch['底稿版本']} 已冻结，{len(eligible)} 张发运单均可出凭证"


def _frozen_requirements(batch: dict[str, Any]) -> list[dict[str, Any]]:
    refreshed = []
    for requirement in batch["取证要求"]:
        shipment = store.find("shipment_honey", _shipment_id(requirement))
        if shipment is None:
            refreshed.append(requirement)
            continue
        fresh = _requirement_row(shipment)
        fresh["_shipment_id"] = requirement["_shipment_id"]
        refreshed.append(fresh)
    return refreshed


def _shipment_id(row: dict[str, Any]) -> int | None:
    sid = _as_int(row.get("_shipment_id"))
    if sid is not None:
        return sid
    for shipment in store.rows("shipment_honey"):
        if _text(shipment.get("登记编号")) == row.get("发运单号"):
            return int(shipment["id"])
    return None


def supplement_batch(batch_id: int) -> tuple[dict[str, Any] | None, str]:
    """补交外审：只给原来缺项、现在齐备的货批出新凭证，并与上次凭证对照。"""
    batch = _STATE["batches"].get(batch_id)
    if batch is None:
        return None, f"审核批次 {batch_id} 不存在"
    if not batch["已送审"]:
        return None, "底稿尚未送审，无需补交"

    gaps = [row for row in _effective_rows(batch) if row["证据状态"] != "齐备"]
    if not gaps:
        return batch, "当前批次没有待补材料事项"

    failures: list[str] = []
    supplements = 0
    for row in gaps:
        shipment_id = _shipment_id(row)
        shipment = store.find("shipment_honey", shipment_id) if shipment_id is not None else None
        if shipment is None:
            failures.append(f"{row['货批编号']}：发运单已不存在")
            continue
        fresh = _requirement_row(shipment)
        if fresh["证据状态"] != "齐备":
            failures.append(f"{row['货批编号']}：{fresh['证据事项']}")
            continue

        previous = next(
            (voucher for voucher in list_vouchers_for_batch(batch)
             if voucher["货批编号"] == row["货批编号"] and voucher["凭证类型"] == "发运合规凭证"),
            None,
        )
        prior_evidence = _previous_evidence_text(batch, row["货批编号"])
        voucher, _ = _issue_voucher(
            batch, fresh, kind="补交发运合规凭证",
            previous_id=previous["凭证编号"] if previous else "",
            previous_evidence=prior_evidence,
        )
        supplements += 1
        batch["补交证据"][row["货批编号"]] = dict(fresh)

    if not supplements:
        batch["最近补交失败"] = _now()
        batch["补交失败说明"] = "；".join(failures)
        _refresh_batch_state(batch)
        return None, "补交未通过，材料仍缺项或过期：" + "；".join(failures)

    batch["补交次数"] = batch.get("补交次数", 0) + 1
    batch["补交时间"] = _now()
    batch.pop("补交失败说明", None)
    _refresh_batch_state(batch)
    if failures:
        batch["状态"] = "待补材料"
        batch["缺项说明"] = "部分补交完成，仍缺项：" + "；".join(failures)
        return batch, f"已补交 {supplements} 张，仍有 {len(failures)} 张缺项"
    return batch, f"已补交 {supplements} 张发运合规凭证"


def batch_snapshot(batch: dict[str, Any]) -> dict[str, Any]:
    """批次列表行：只暴露审核进度，不带客户资料。"""
    return {
        "id": batch["id"],
        "审核批次": batch["审核批次"],
        "外审客户": batch["外审客户"],
        "外审员": batch["外审员"],
        "状态": batch["状态"],
        "底稿版本": batch["底稿版本"],
        "底稿冻结": batch["底稿冻结"],
        "已送审": batch["已送审"],
        "送审时间": batch.get("送审时间", ""),
        "发运单数": len(batch["取证要求"]),
        "凭证数": len(batch["凭证"]),
        "补交次数": batch.get("补交次数", 0),
        "创建时间": batch["创建时间"],
        "缺项说明": batch.get("缺项说明", ""),
    }


def batch_detail(batch: dict[str, Any]) -> dict[str, Any]:
    data = batch_snapshot(batch)
    data.update({
        "底稿行": _working_paper_rows(batch),
        "补交行": [
            {**row, "底稿版本": batch["底稿版本"]}
            for row in _effective_rows(batch)
            if row["货批编号"] in batch.get("补交证据", {})
        ],
        "凭证": [
            {"id": voucher["id"], **{field: voucher.get(field) for field in VOUCHER_FIELDS}}
            for voucher in list_vouchers_for_batch(batch)
        ],
    })
    return data


def candidate_shipments() -> list[dict[str, Any]]:
    """可选货批：带资格预览，但不带收货客户等外场客户资料。"""
    rows = []
    for shipment in store.rows("shipment_honey"):
        if shipment.get("status") == "已撤回":
            continue
        requirement = _requirement_row(shipment)
        rows.append({
            "id": shipment.get("id"),
            "发运单号": requirement["发运单号"],
            "货批编号": requirement["货批编号"],
            "关联蜂场": requirement["关联蜂场"],
            "发运日期": requirement["发运日期"],
            "发运状态": shipment.get("status"),
            "关联产品": requirement["关联产品"],
            "认证版本": requirement["认证版本"],
            "有效期限": requirement["有效期限"],
            "资格结论": requirement["资格结论"],
            "证据状态": requirement["证据状态"],
            "证据事项": requirement["证据事项"],
        })
    return rows


def certificate_archive() -> list[dict[str, Any]]:
    """认证档案导出底稿时的档案侧视图，含待确认更正版。"""
    return [
        {
            "认证档案号": f"cert_organic#{cert.get('id')}",
            "登记编号": _text(cert.get("登记编号")),
            "认证标准": _text(cert.get("认证标准")),
            "审核机构": _text(cert.get("审核机构")),
            "关联蜂场": cert.get("关联蜂场"),
            "关联产品": _text(cert.get("关联产品")),
            "取证日期": _text(cert.get("取证日期")),
            "有效期限": _text(cert.get("有效期限")),
            "生效版本": _text(cert.get("生效版本")),
            "状态": _text(cert.get("status")),
        }
        for cert in store.rows("cert_organic")
    ]


def working_paper_csv(batch: dict[str, Any]) -> str:
    return _csv_text(WORKING_PAPER_FIELDS, _working_paper_rows(batch))


def voucher_csv(voucher: dict[str, Any]) -> str:
    return _csv_text(VOUCHER_FIELDS, [voucher])


def supplement_csv(batch: dict[str, Any]) -> str:
    rows = [
        {**row, "底稿版本": batch["底稿版本"]}
        for row in _effective_rows(batch)
        if row["货批编号"] in batch.get("补交证据", {})
    ]
    return _csv_text(WORKING_PAPER_FIELDS, rows)
