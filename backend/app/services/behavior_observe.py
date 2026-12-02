"""行为观测领域服务：L6链起点(行为观测→数据分析)。

同夜续办补充流程：
- 观测员通过「补证入口」提交同夜修订、次日新观察，不覆盖被退回的原观测。
- 审核员先登记“同夜真实可核范围”（如 17 到 24 只）与尚缺时段，区间不是最终值。
- 照片核查把同夜数量收紧为 19 只后，审核员重新审核通过，数据分析才能保存新一轮比较。
- 「专项补查」只能从分析负责人派出的原草稿缺失时段接领，回交只对应当夜缺失时段；
  没有派单时观测组不会出现新派单。
"""
from __future__ import annotations

from typing import Any

from app.services import night_analysis as night
from app.services.base import BaseModuleService
from app.store import store


class BehaviorObserveService(BaseModuleService):
    MODULE = "behavior_observe"
    ENTITY = "观测记录"
    LIST_FIELDS = [
        "观测对象", "行为类型", "起止时间", "参与个体数", "环境条件", "观测人", "观测日期",
        "备注说明", "记录类型", "同夜归属", "观测时段", "缺失时段", "可核数量下限",
        "可核数量上限", "补证状态", "派单状态", "专项补查编号",
    ]
    REQUIRED_FIELDS = ["观测对象", "行为类型", "起止时间"]
    STATUS_ORDER = ["待提交", "已提交", "已审核", "待补充"]
    ACTION_RULES = {
        "提交记录": "已提交",
        "审核通过": "已审核",
        "退回补充": "待补充",
        "登记同夜可核范围": "已提交",
        "接领专项补查": "已提交",
        "回交专项补查": "已提交",
    }
    NEGATIVE_ACTIONS = ["退回补充"]

    # ── 查询辅助 ──────────────────────────────────────────

    def supplement_workbench(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        returned = [
            night.observation_summary(row) | {"待办类型": "退回观测，需补证"}
            for row in rows
            if night.is_returned(row) or row.get("补证状态") == "待登记可核范围"
        ]
        dispatched = [
            night.observation_summary(row) | {
                "待办类型": "专项补查",
                "专项补查编号": row.get("专项补查编号"),
                "缺失时段": row.get("缺失时段"),
            }
            for row in rows
            if str(row.get("派单状态") or "") in ("待接领", "已接领")
        ]
        pending_review = [
            night.observation_summary(row)
            for row in rows
            if str(row.get("status") or "") == "已提交"
        ]
        return {
            "returned": returned,
            "special_tasks": dispatched,
            "pending_review": pending_review,
            "count": len(returned) + len(dispatched),
        }

    # ── 创建：原观测 / 补证入口 ──────────────────────────

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        record_type = str(values.get("记录类型") or "").strip()
        missing = []
        for field in self.REQUIRED_FIELDS:
            if str(values.get(field, "")).strip():
                continue
            # 补证记录沿用原观测时段，起止时间可由关联记录补齐
            if field == "起止时间" and record_type in (night.SAME_NIGHT_REVISION, night.NEXT_DAY):
                continue
            missing.append(field)
        if missing:
            return None, missing

        if record_type == night.NEXT_DAY:
            return self._create_next_day(values)
        if record_type == night.SAME_NIGHT_REVISION:
            return self._create_revision(values)
        return self._create_original(values)

    def _create_original(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        if not entry.get("记录类型"):
            entry["记录类型"] = night.ORIGINAL
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _create_revision(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        original_id = night.as_int(values.get("关联原记录"))
        night_key = str(values.get("同夜归属") or "").strip()
        if original_id is None:
            return None, ["同夜修订必须填写关联原记录ID"]
        original = store.find(self.MODULE, original_id)
        if original is None:
            return None, [f"关联原记录 {original_id} 不存在"]
        if not night_key:
            night_key = night.night_of(original)
        if not night_key:
            return None, ["关联原记录缺少观测日期，无法确定同夜归属"]
        if str(original.get("status") or "") != "待补充":
            return None, ["同夜修订只能针对已被退回的原观测，请先退回原记录再补证"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["记录类型"] = night.SAME_NIGHT_REVISION
        entry["同夜归属"] = night_key
        entry["关联原记录"] = original_id
        if not entry.get("观测时段"):
            entry["观测时段"] = original.get("观测时段") or original.get("起止时间")
        if not entry.get("缺失时段"):
            entry["缺失时段"] = original.get("缺失时段") or values.get("缺失时段") or ""
        entry["原记录保留"] = True
        entry["补证状态"] = "待登记可核范围"
        entry["派单状态"] = ""
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = True
        rows.append(entry)

        # 被退回的原观测保留可查，但不再具备正式资格
        original["原记录保留"] = True
        original["正式资格"] = False
        return entry, []

    def _create_next_day(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        night_key = str(values.get("同夜归属") or "").strip()
        if not night_key:
            start = str(values.get("起止时间") or values.get("观测日期") or "")
            night_key = start[:10] if start else ""
        if not night_key:
            return None, ["次日新观察必须填写同夜归属（所对照的当夜日期）"]
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["记录类型"] = night.NEXT_DAY
        entry["同夜归属"] = night_key
        entry["补证状态"] = "次日观察"
        entry["用于同夜"] = False
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    # ── 动作 ──────────────────────────────────────────────

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        values = self.action_values()
        record_type = str(entry.get("记录类型") or night.ORIGINAL)

        if action == "提交记录":
            return self._submit(entry, values)
        if action == "审核通过":
            return self._approve(entry, values)
        if action == "退回补充":
            return self._return(entry, values)
        if action == "登记同夜可核范围":
            return self._register_range(entry, values)
        if action == "接领专项补查":
            return self._claim(entry)
        if action == "回交专项补查":
            return self._return_special(entry, values)
        if action == "提交次日观察":
            return self._submit_next_day(entry, values)

        return None, f"动作「{action}」不适用于当前记录类型「{record_type}」"

    def _submit(self, entry: dict[str, Any], values: dict[str, Any]):
        if not entry.get("观测日期"):
            return None, "请先填写观测日期"
        if night.is_next_day(entry):
            return self._submit_next_day(entry, values)
        entry["status"] = "已提交"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已提交"

    def _submit_next_day(self, entry: dict[str, Any], values: dict[str, Any]):
        entry["观测日期"] = str(entry.get("观测日期") or values.get("观测日期") or "").strip()
        if not entry["观测日期"]:
            return None, "请先填写观测日期"
        entry["记录类型"] = night.NEXT_DAY
        entry["用于同夜"] = False
        entry["补证状态"] = "次日观察"
        entry["status"] = "已提交"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, "次日新观察已提交；仅作次日独立回查，不能用于同夜"

    def _approve(self, entry: dict[str, Any], values: dict[str, Any]):
        if night.is_next_day(entry):
            if night.as_int(entry.get("参与个体数")) is None:
                return None, "次日新观察缺少可解析的参与个体数，请补充后再审核"
            entry["status"] = "已审核"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["用于同夜"] = False
            return entry, "次日新观察已审核；该计数不能用于同夜分析"

        low = night.as_int(entry.get("可核数量下限"))
        high = night.as_int(entry.get("可核数量上限"))
        review_decision = str(values.get("审核结论") or entry.get("审核结论") or "").strip()
        narrow = night.parse_interval(
            values.get("核准数量") or values.get("收紧后的同夜数量") or ""
        )
        if narrow and narrow[0] == narrow[1]:
            low = high = narrow[0]
            entry["参与个体数"] = str(narrow[0])
            entry["可核数量下限"] = narrow[0]
            entry["可核数量上限"] = narrow[1]
            review_decision = review_decision or "范围已收紧为可核同夜计数"
        if low is not None and high is not None:
            if low > high:
                return None, f"可核范围下限 {low} 大于上限 {high}，请核实后重新登记"
            if low != high and not (narrow and narrow[0] == narrow[1]):
                return None, (
                    f"同夜范围仍是 {low} 到 {high} 只，尚未收紧为单一可核数量；"
                    "请先登记更窄的同夜区间或由照片核查核准后再审核通过"
                )
            entry["补证状态"] = "已核准"
        entry["status"] = "已审核"
        entry["pending"] = False
        entry["abnormal"] = review_decision == "区间未完全审核"
        if review_decision:
            entry["审核说明"] = review_decision
        return entry, f"{self.ENTITY}已审核"

    def _return(self, entry: dict[str, Any], values: dict[str, Any]):
        reason = str(values.get("退回原因") or values.get("备注说明") or "").strip()
        if not reason:
            return None, "退回补充时请填写退回原因"
        entry["status"] = "待补充"
        entry["pending"] = True
        entry["abnormal"] = True
        entry["原记录保留"] = True
        entry["正式资格"] = False
        entry["退回原因"] = reason
        return entry, "观测记录已退回补充；原记录保留可查，但不再具备正式资格"

    def _register_range(self, entry: dict[str, Any], values: dict[str, Any]):
        if night.is_next_day(entry):
            return None, "次日新观察不能登记为同夜可核范围"
        if str(entry.get("记录类型") or "") == night.ORIGINAL:
            return None, "原观测不重登范围；请通过补证入口提交同夜修订后再登记范围"
        raw = values.get("可核数量范围")
        interval = night.parse_interval(raw) if raw else None
        if interval is None:
            low = night.as_int(values.get("可核数量下限"))
            high = night.as_int(values.get("可核数量上限"))
            if low is not None and high is not None:
                raw = [low, high]
        if not raw:
            raw = [entry.get("可核数量下限"), entry.get("可核数量上限")]
        interval = night.parse_interval(raw)
        if interval is None:
            return None, "请登记同夜真实可核的数量范围，例如「17 到 24」"
        low, high = interval
        if low == high:
            return None, "登记可核范围时请给出真实区间；已核成单一数值请直接重新审核并填写核准数量"
        missing_segment = str(values.get("缺失时段") or entry.get("缺失时段") or "").strip()
        if not missing_segment:
            return None, "请补充尚缺的时段，专项补查只回交这一段"
        entry["可核数量下限"] = low
        entry["可核数量上限"] = high
        entry["缺失时段"] = missing_segment
        entry["补证状态"] = "区间未完全审核"
        entry["正式资格"] = False
        entry["status"] = "已提交"
        entry["pending"] = True
        entry["abnormal"] = True
        entry["审核说明"] = (
            f"同夜真实可核范围 {low} 到 {high} 只，尚缺时段「{missing_segment}」；"
            "区间不是最终值，不得作为正式结论"
        )
        return entry, (
            f"已登记同夜可核范围 {low} 到 {high} 只，尚缺时段「{missing_segment}」；"
            "原记录与次日观察均保留，但区间仍不是最终值"
        )

    def _claim(self, entry: dict[str, Any]):
        if str(entry.get("派单状态") or "") != "待接领":
            return None, "当前没有可接领的专项补查派单"
        entry["派单状态"] = "已接领"
        entry["status"] = "已提交"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, (
            f"已接领专项补查 {entry.get('专项补查编号')}，只补查当夜缺失时段"
            f"「{entry.get('缺失时段')}」，不得用次日观察替代"
        )

    def _return_special(self, entry: dict[str, Any], values: dict[str, Any]):
        if str(entry.get("派单状态") or "") != "已接领":
            return None, "专项补查尚未接领，不能回交"
        segment = str(values.get("回交时段") or entry.get("缺失时段") or "").strip()
        missing = str(entry.get("缺失时段") or "").strip()
        if not segment:
            return None, "请填写本次补查覆盖的时段"
        if missing and segment != missing and missing not in segment and segment not in missing:
            return None, f"回交时段「{segment}」与当夜缺失时段「{missing}」不一致，只能回交缺失时段"
        if night.is_next_day(entry):
            return None, "次日观察不能作为专项补查回交"
        evidence = str(values.get("补查结果") or "").strip()
        if not evidence:
            return None, "请填写补查结果或证据来源"
        narrow = night.parse_interval(values.get("可核范围") or "")
        if narrow and narrow[0] == narrow[1]:
            entry["参与个体数"] = str(narrow[0])
            entry["可核数量下限"] = entry["可核数量上限"] = narrow[0]
        elif narrow:
            entry["可核数量下限"], entry["可核数量上限"] = narrow
        entry["观测时段"] = segment
        entry["补查结果"] = evidence
        entry["派单状态"] = "已回交"
        entry["补证状态"] = "待重新审核"
        entry["正式资格"] = False
        entry["status"] = "已提交"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, (
            f"专项补查 {entry.get('专项补查编号')} 已回交，仅覆盖当夜缺失时段「{segment}」；"
            "回交后仍需重新审核，核准前不能发布正式比较"
        )

    # ── 可用动作 ──────────────────────────────────────────

    def available_actions(self, entry: dict[str, Any]) -> list[str]:
        record_type = str(entry.get("记录类型") or night.ORIGINAL)
        status = str(entry.get("status") or "")
        if record_type == night.NEXT_DAY:
            if status == "待提交":
                return ["提交记录"]
            if status == "已提交":
                return ["审核通过"]
            return []
        if record_type in (night.SAME_NIGHT_REVISION, night.SPECIAL_RETURN):
            dispatch = str(entry.get("派单状态") or "")
            if dispatch == "待接领":
                return ["接领专项补查"]
            if dispatch == "已接领":
                return ["回交专项补查"]
            actions = []
            if status == "待提交":
                actions.append("提交记录")
                actions.append("登记同夜可核范围")
            if status == "已提交":
                actions.append("登记同夜可核范围")
                actions.append("审核通过")
            if status == "待补充":
                actions.append("退回补充")
            return actions
        # 被退回的原观测保留可查；它不再能通过原路径审核，只能由补证入口新建修订
        if status == "待补充":
            return []
        return super().available_actions(entry)
