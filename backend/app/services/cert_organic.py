"""有机认证领域服务：管理有机认证档案，关联蜂场和产品，认证有效期为发运交付提供合规依据。"""
from __future__ import annotations

import re
from typing import Any
from datetime import datetime, date

from app.services.base import BaseModuleService
from app.store import store


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _parse_date(value: Any) -> date | None:
    try:
        return datetime.strptime(_text(value), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _version_key(value: Any) -> tuple[int, ...]:
    numbers = re.findall(r"[0-9]+", _text(value))
    return tuple(int(item) for item in numbers) or (0,)


class CertOrganicService(BaseModuleService):
    MODULE = "cert_organic"
    ENTITY = "认证档案"
    OPERATION_TERM = "更新认证"
    LIST_FIELDS = ["认证标准", "审核机构", "取证日期", "有效期限", "关联蜂场", "关联产品", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["认证标准", "审核机构", "取证日期", "关联蜂场"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"更新认证": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def validate_create(self, values: dict[str, Any]) -> tuple[bool, str]:
        apiary_id = values.get("关联蜂场")
        if apiary_id is not None:
            try:
                aid = int(apiary_id)
            except (ValueError, TypeError):
                return False, f"关联蜂场 ID 无效：{apiary_id}"
            if not store.exists("apiary_site", aid):
                return False, f"关联蜂场 {aid} 不存在或已被撤回"
        return True, ""

    def validate_action(self, entry: dict[str, Any], action: str) -> tuple[bool, str]:
        if action == "更新认证":
            apiary_id = entry.get("关联蜂场")
            if apiary_id is not None:
                try:
                    aid = int(apiary_id)
                except (ValueError, TypeError):
                    return False, f"关联蜂场 ID 无效：{apiary_id}"
                if not store.exists_confirmed("apiary_site", aid):
                    return False, f"关联蜂场 {aid} 未确认，请先确认蜂场后再更新认证"
        return True, ""

    def effective_cert(
        self, apiary_id: int, product_name: str | None, at: date, *,
        block_on_correction: bool = True,
    ) -> tuple[dict[str, Any] | None, str]:
        """取指定日期当天实际适用的认证版本。

        Returns (cert_or_None, reason). reason 用于说明为什么没有可用版本。
        block_on_correction=True 用于外审取证：更晚的更正版尚未确认时，
        宁可停在等待证书确认，也不擅自引用旧版；发运确认则按当日已生效的
        证书判断，不被未生效的更正版挡住。
        """
        certs = store.find_by_field(self.MODULE, "关联蜂场", str(apiary_id))
        if product_name:
            certs = [cert for cert in certs if _text(cert.get("关联产品")) == product_name]

        confirmed = [cert for cert in certs if cert.get("status") == "已确认"]
        if block_on_correction:
            confirmed_keys = [_version_key(cert.get("生效版本")) for cert in confirmed]
            latest_confirmed_key = max(confirmed_keys, default=None)
            corrections = [
                cert for cert in certs
                if cert.get("status") == "待确认"
                and (latest_confirmed_key is None
                     or _version_key(cert.get("生效版本")) > latest_confirmed_key)
            ]
            if corrections:
                correction = max(corrections, key=lambda cert: _version_key(cert.get("生效版本")))
                return None, f"更正版证书 {_text(correction.get('登记编号')) or correction.get('id')} 尚未确认"

        applicable = []
        for cert in confirmed:
            issued = _parse_date(cert.get("取证日期"))
            expiry = _parse_date(cert.get("有效期限"))
            if issued and expiry and issued <= at <= expiry:
                applicable.append(cert)
        if applicable:
            chosen = max(
                applicable,
                key=lambda cert: (_version_key(cert.get("生效版本")), _parse_date(cert.get("取证日期"))),
            )
            return chosen, f"{'发运当日' if block_on_correction else '当日'}适用认证版本 {_text(chosen.get('生效版本'))}"

        expired = [
            cert for cert in confirmed
            if (expiry := _parse_date(cert.get("有效期限"))) is not None and expiry < at
        ]
        if expired:
            chosen = max(expired, key=lambda cert: _version_key(cert.get("生效版本")))
            return None, f"{'发运当日' if block_on_correction else '当日'}认证已过有效期 {_text(chosen.get('有效期限'))}"

        return None, "发运当日无已生效的此产品认证版本"

    def check_cert_valid(self, apiary_id: int, product_name: str | None = None) -> tuple[bool, str]:
        """检查指定蜂场和产品的有机认证当前是否有效（发运交付确认时使用）。
        Returns (is_valid, message)."""
        cert, reason = self.effective_cert(
            apiary_id, product_name, date.today(), block_on_correction=False)
        if cert is None:
            return False, f"蜂场 {apiary_id} 未找到有效的有机认证，请先完成认证更新"
        if product_name and _text(cert.get("关联产品")) != product_name:
            return False, f"蜂场 {apiary_id} 的「{product_name}」产品暂未获得有效有机认证"
        return True, ""