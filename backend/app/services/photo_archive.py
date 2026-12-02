"""影像档案领域服务：L7链起点(影像档案→研究成果)。拍摄对象必须关联物种登记。

同夜照片核查：照片可以记录同夜归属，由审核人核准同夜数量（例如 19 只）。
核准后该照片才是同夜分析的正式来源；未核准时不得代替观测计数。
"""
from __future__ import annotations

from typing import Any

from app.services import night_analysis as night
from app.services.base import BaseModuleService
from app.store import store


class PhotoArchiveService(BaseModuleService):
    MODULE = "photo_archive"
    ENTITY = "影像记录"
    LIST_FIELDS = [
        "拍摄对象", "拍摄地点", "影像类型", "存储路径", "拍摄时间", "拍摄人", "标签信息",
        "备注说明", "同夜归属", "核查数量", "核查状态", "核查人",
    ]
    REQUIRED_FIELDS = ["拍摄对象", "拍摄地点", "影像类型"]
    STATUS_ORDER = ["待整理", "已整理", "已归档", "待标注"]
    ACTION_RULES = {"整理归档": "已整理", "添加标签": "已归档", "标注信息": "待标注", "核准同夜数量": "已归档"}
    NEGATIVE_ACTIONS = []

    def available_actions(self, entry: dict[str, Any]) -> list[str]:
        actions = super().available_actions(entry)
        if str(entry.get("同夜归属") or "") and str(entry.get("核查状态") or "") != "已核准":
            if "核准同夜数量" not in actions:
                actions.append("核准同夜数量")
        return actions

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        subject = str(entry.get("拍摄对象", ""))

        if action == "核准同夜数量":
            return self._verify_night(entry, self.action_values())

        if action == "整理归档":
            if not entry.get("拍摄时间"):
                return None, "请先填写拍摄时间"
            animal_name = (
                subject.split("#")[0].strip()
                .replace("群", "").replace("活动", "").replace("进食", "")
                .replace("产仔", "").replace("领地标记", "").strip()
                if "#" in subject else subject.split("群")[0].split("活动")[0].split("进食")[0]
                .split("产仔")[0].split("领地标记")[0].split("求偶")[0].split("饮水")[0].strip()
            )
            species_rows = store.rows("species_register")
            if animal_name and not any(r for r in species_rows if animal_name in str(r.get("物种名称", ""))):
                entry["备注说明"] = str(entry.get("备注说明", "")) + f"（物种「{animal_name}」未在物种登记中）"

        if action == "添加标签":
            if not str(entry.get("标签信息", "")).strip():
                return None, "请先填写标签信息"

        if action == "标注信息":
            entry["pending"] = True
            entry["abnormal"] = True

        entry["status"] = target
        entry["pending"] = target not in ("已归档", "待标注")
        return entry, f"{self.ENTITY}已{action}"

    def _verify_night(self, entry: dict[str, Any], values: dict[str, Any]):
        night_key = str(values.get("同夜归属") or entry.get("同夜归属") or "").strip()
        if not night_key:
            return None, "该照片没有同夜归属，不能核准为同夜数量"
        count = night.as_int(values.get("核查数量") or entry.get("核查数量"))
        if count is None:
            return None, "请填写照片核出的同夜数量（单一数值）"

        segment = str(values.get("核查时段") or entry.get("核查时段") or "").strip()
        verifier = str(values.get("核查人") or entry.get("核查人") or "").strip()
        if not verifier:
            return None, "请填写核查人"
        entry["同夜归属"] = night_key
        entry["核查数量"] = count
        entry["核查状态"] = "已核准"
        entry["核查人"] = verifier
        if segment:
            entry["核查时段"] = segment
        entry["备注说明"] = (
            str(entry.get("备注说明", "")).rstrip("；。")
            + f"；照片核查同夜 {night_key} 数量为 {count} 只（核准人 {verifier}）"
        )
        entry["status"] = "已归档"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, f"照片已核准同夜数量 {count} 只；可作为同夜正式来源，但不是次日计数"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        if not entry.get("核查状态"):
            entry["核查状态"] = "待核查"
        rows.append(entry)
        return entry, []
