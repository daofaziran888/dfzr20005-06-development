"""有机外审取证：底稿导出、发运当日资格、补交与重下的业务规则测试。"""
from __future__ import annotations

import pytest

from app.services import organic_audit
from app.services.cert_organic import CertOrganicService
from app.store import store


@pytest.fixture(autouse=True)
def clean_audit_state():
    """每个用例独立：审计状态和示例数据都还原，避免动作污染后续用例。"""
    original = {name: [dict(row) for row in rows] for name, rows in store._tables.items()}
    organic_audit.reset_state()
    yield
    store._tables = original
    organic_audit.reset_state()


def _create_batch(*shipment_ids: int):
    batch, message = organic_audit.create_batch(
        shipment_ids=list(shipment_ids), client_name="外审机构", auditor="外审员",
    )
    assert batch is not None, message
    return batch


def test_candidates_expose_only_qualification_fields():
    rows = organic_audit.candidate_shipments()
    by_id = {row["id"]: row for row in rows}
    assert {1, 2} <= set(by_id)
    for row in rows:
        assert "收货客户" not in row
        assert "物流方式" not in row
    assert by_id[1]["货批编号"] == "TRAC-1-1-1"


def test_shipped_batch_cites_cert_version_effective_on_shipment_date():
    batch = _create_batch(1)
    row = batch["取证要求"][0]
    assert row["资格结论"] == "资格有效"
    assert row["认证版本"] == "V1.0"
    assert row["认证登记编号"] == "CERT-2026-001"
    assert row["有效期限"] == store.find("cert_organic", 1)["有效期限"]


def test_corrected_pending_cert_stops_batch_before_issuing():
    batch = _create_batch(1, 2)
    pending = batch["取证要求"][1]
    assert pending["资格结论"] == "等待证书确认"
    assert pending["认证登记编号"] == "CERT-2026-002-R1"
    assert pending["证据状态"] == "缺项"

    batch, message = organic_audit.submit_batch(batch["id"])
    assert batch is not None, message
    assert batch["状态"] == "待补材料"
    assert len(batch["凭证"]) == 1
    assert "TRAC-2-2-2" in batch["缺项说明"]


def test_single_working_paper_version_before_deadline():
    batch = _create_batch(1)
    batch, _ = organic_audit.submit_batch(batch["id"])
    assert batch["已送审"] is True
    again, message = organic_audit.submit_batch(batch["id"])
    assert again is None
    assert "只能交一版" in message


def test_single_shipment_working_paper_does_not_bleed_across_batches():
    batch = _create_batch(1)
    text = organic_audit.working_paper_csv(batch)
    assert "SHIP-2026-001" in text
    assert "SHIP-2026-002" not in text
    assert "收货客户" not in text
    assert "北京天然食品贸易有限公司" not in text
    for field in ("认证版本", "有效期限", "取证日期"):
        assert field in text


def test_voucher_redownload_keeps_frozen_evidence():
    batch = _create_batch(1)
    batch, _ = organic_audit.submit_batch(batch["id"])
    voucher = organic_audit.list_vouchers_for_batch(batch)[0]
    frozen = dict(voucher)
    # 模拟认证档案被改写：重下凭证仍应回放发出时的证据。
    store.find("cert_organic", 1)["生效版本"] = "V9.9"
    redownload = organic_audit.get_voucher(voucher["id"])
    assert redownload["认证版本"] == "V1.0"
    assert organic_audit.voucher_csv(redownload).count("V1.0") >= 1
    assert redownload["证据指纹"] == frozen["证据指纹"]
    assert redownload["发运单号"] == "SHIP-2026-001"


def test_failed_submit_marks_batch_for_resubmission_then_retry_uses_corrected_cert():
    batch = _create_batch(2)
    rejected, message = organic_audit.submit_batch(batch["id"])
    assert rejected is None
    assert "送审失败" in message
    assert batch["已送审"] is False
    assert batch["状态"] == "送审失败"
    assert batch["凭证"] == []

    # 乙货办完：发运确认 + 更正证书确认。
    shipment_svc = __import__("app.services", fromlist=["service_for"]).service_for("shipment_honey")
    shipment_svc.run_action(2, "确认发运")
    cert_svc = CertOrganicService()
    cert_svc.run_action(3, "更新认证")
    valid, msg = cert_svc.check_cert_valid(2, "长白山椴树蜂蜜")
    assert valid, msg

    retried, message = organic_audit.submit_batch(batch["id"])
    assert retried is not None, message
    assert retried["状态"] == "已送审"
    voucher = organic_audit.list_vouchers_for_batch(retried)[0]
    # 更正版证书已确认生效，故按发运当日适用版本出证。
    assert voucher["认证版本"] == "V1.1"
    assert voucher["认证登记编号"] == "CERT-2026-002-R1"
    assert voucher["资格结论"] == "资格有效"
    assert voucher["发运单号"] == "SHIP-2026-002"


def test_supplement_issues_voucher_linked_to_previous_and_keeps_original_paper():
    batch = _create_batch(1, 2)
    batch, _ = organic_audit.submit_batch(batch["id"])
    assert batch["状态"] == "待补材料"

    # 补交前仍缺项，不应出新凭证。
    blocked, message = organic_audit.supplement_batch(batch["id"])
    assert blocked is None
    assert "仍缺项" in message

    # 办完乙：发运确认 + 更正证书确认。
    from app.services import service_for

    service_for("shipment_honey").run_action(2, "确认发运")
    CertOrganicService().run_action(3, "更新认证")

    batch, message = organic_audit.supplement_batch(batch["id"])
    assert batch is not None, message
    assert batch["状态"] == "已补交"
    supplements = [v for v in organic_audit.list_vouchers_for_batch(batch) if v["凭证类型"] == "补交发运合规凭证"]
    assert len(supplements) == 1
    supplement = supplements[0]
    assert supplement["货批编号"] == "TRAC-2-2-2"
    # 该货批首次送审时缺项、没有发过凭证，补交凭证对照的是上次底稿证据。
    assert supplement["前次凭证"] == ""
    assert supplement["前次证据"].startswith("等待证书确认")
    assert "CERT-2026-002-R1" in supplement["前次证据"]
    # 更正版证书已确认且覆盖发运当日，补交按发运当日适用版本出证。
    assert supplement["认证版本"] == "V1.1"
    assert supplement["认证登记编号"] == "CERT-2026-002-R1"

    # 已交底稿仍是原版两行，不被补交改写。
    papers = organic_audit._working_paper_rows(batch)
    assert len(papers) == 2
    original = next(row for row in papers if row["货批编号"] == "TRAC-2-2-2")
    assert original["底稿版本"] == "V1"
    assert original["资格结论"] == "等待证书确认"


def test_supplement_keeps_second_submission_from_issuing_again():
    batch = _create_batch(1, 2)
    organic_audit.submit_batch(batch["id"])
    from app.services import service_for

    service_for("shipment_honey").run_action(2, "确认发运")
    CertOrganicService().run_action(3, "更新认证")
    batch, _ = organic_audit.supplement_batch(batch["id"])
    assert batch["补交次数"] == 1
    again, message = organic_audit.supplement_batch(batch["id"])
    assert again is not None
    assert "没有待补材料事项" in message


def test_shipment_linked_to_latest_compliance_voucher():
    batch = _create_batch(1, 2)
    organic_audit.submit_batch(batch["id"])
    from app.services import service_for

    service_for("shipment_honey").run_action(2, "确认发运")
    CertOrganicService().run_action(3, "更新认证")
    organic_audit.supplement_batch(batch["id"])

    shipment1 = store.find("shipment_honey", 1)
    shipment2 = store.find("shipment_honey", 2)
    assert shipment1["外审资格结论"] == "资格有效"
    assert shipment1["外审认证版本"] == "V1.0"
    assert shipment2["外审资格结论"] == "资格有效"
    assert shipment2["外审凭证"].startswith("VC-")


def test_expired_cert_lot_goes_to_supplement_pending():
    # 造一张发运日期晚于认证有效期限的发运单：发运当日证书已过期。
    from datetime import date, timedelta

    shipment_svc = __import__("app.services", fromlist=["service_for"]).service_for("shipment_honey")
    late_date = (date.today() + timedelta(days=90)).strftime("%Y-%m-%d")
    entry, missing = shipment_svc.create_entry({
        "收货客户": "测试客户", "物流方式": "冷藏车", "发运日期": late_date,
        "关联蜂场": 1, "关联仓储记录": 1,
    })
    assert entry is not None, missing
    shipment_svc.run_action(entry["id"], "确认发运")

    batch = _create_batch(1, entry["id"])
    expired_row = next(row for row in batch["取证要求"] if row["发运单号"] != "SHIP-2026-001")
    assert expired_row["资格结论"] == "资格过期"
    assert expired_row["证据状态"] == "过期"

    batch, message = organic_audit.submit_batch(batch["id"])
    assert batch is not None, message
    assert batch["状态"] == "待补材料"
    assert len(batch["凭证"]) == 1
    assert expired_row["货批编号"] in batch["缺项说明"]
    assert "过期" in batch["缺项说明"]
