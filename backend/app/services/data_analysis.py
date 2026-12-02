"""数据分析领域服务：L5链终点+L6链终点(栖息地+行为→数据分析)。

同夜续办入口：
- 同一分析的最后一条已审核观测被退回、又收到迟到更正时，分析员从「原草稿」继续。
- 有暂存材料但尚未完全审核时，只能保存未定比较；区间不是最终值。
- 观测组专项补查只能从这份草稿的缺失时段派出；只保留草稿时不产生派单。
- 次日已审核计数不能代替同夜；没有真正可用的同夜观测时不得生成正式结论。
- 无论是否派单，核准前都不能发布正式比较；核准时只能发布当夜可核的精确数量。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import night_analysis as night
from app.services.base import BaseModuleService
from app.store import store


class DataAnalysisService(BaseModuleService):
    MODULE = "data_analysis"
    ENTITY = "分析记录"
    LIST_FIELDS = [
        "分析主题", "数据来源", "分析方法", "分析结论", "可视化产出", "分析人", "分析日期",
        "备注说明", "同夜归属", "比较基线数量", "比较基线夜", "比较草稿", "正式比较",
        "草稿状态", "核准", "对照记录", "历史快照",
    ]
    REQUIRED_FIELDS = ["分析主题", "数据来源", "分析方法"]
    STATUS_ORDER = ["待分析", "分析中", "已报告", "待复核"]
    ACTION_RULES = {
        "开始分析": "分析中",
        "提交报告": "已报告",
        "申请复核": "待复核",
        "暂存比较": "分析中",
        "保留草稿": "分析中",
        "派发专项补查": "分析中",
        "保存新一轮比较": "分析中",
        "核准正式比较": "分析中",
        "发布正式比较": "已报告",
    }
    NEGATIVE_ACTIONS = []

    def available_actions(self, entry: dict[str, Any]) -> list[str]:
        detail = night.build_detail(entry)
        status = str(entry.get("status") or "")
        actions = []
        if status == "待分析":
            actions.append("开始分析")
        gates = detail["gates"]
        if (status in ("待分析", "分析中") and gates["can_stage"]
                and str(entry.get("草稿状态") or "") not in (night.STAGED, night.RETAINED)):
            actions.append("暂存比较")
        if gates["can_retain"]:
            actions.append("保留草稿")
        if gates["can_dispatch"]:
            actions.append("派发专项补查")
        if status in ("待分析", "分析中") and gates["can_save_new_round"]:
            actions.append("保存新一轮比较")
        if gates["can_approve"]:
            actions.append("核准正式比较")
        if gates["can_publish"]:
            actions.append("发布正式比较")
        if status in ("待分析", "分析中") and (
            gates["has_valid_observation"] or not str(entry.get("同夜归属") or "")
        ):
            actions.append("提交报告")
        if status in ("分析中", "已报告"):
            actions.append("申请复核")
        return actions

    # ── 动作 ──────────────────────────────────────────────

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        values = self.action_values()
        night_key = str(entry.get("同夜归属") or "")

        if action == "开始分析":
            return self._start(entry)
        if action == "提交报告":
            return self._submit_report(entry, night_key)
        if action == "申请复核":
            return self._request_review(entry)

        if action == "暂存比较":
            return self._stage(entry, values)
        if action == "保留草稿":
            return self._retain(entry)
        if action == "派发专项补查":
            return self._dispatch(entry, values)
        if action == "保存新一轮比较":
            return self._save_round(entry, values)
        if action == "核准正式比较":
            return self._approve(entry, values)
        if action == "发布正式比较":
            return self._publish(entry, values)

        return None, f"动作「{action}」不在本模块可执行范围"

    def _start(self, entry: dict[str, Any]):
        if not entry.get("分析日期"):
            return None, "请先填写分析日期"
        source_modules = str(entry.get("数据来源", "")).replace("+", " ").replace("_", " ").split(" ")
        source_keys = [s.strip() for s in source_modules if s.strip() and not s.strip().isdigit()]
        for sk in source_keys:
            if sk in store.module_names():
                src_rows = store.rows(sk)
                if len(src_rows) < 3:
                    return None, f"数据源「{sk}」仅有{len(src_rows)}条数据，不满足最小分析样本量(3)"
        entry["status"] = "分析中"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已开始分析"

    def _submit_report(self, entry: dict[str, Any], night_key: str):
        if night_key and "behavior_observe" in str(entry.get("数据来源", "")):
            if not night.build_detail(entry)["gates"]["has_valid_observation"]:
                return None, (
                    "该期没有任何真正可用的同夜观测，不得生成正式结论；"
                    "请先完成同夜补证或保存待核准比较"
                )
        if not str(entry.get("分析结论", "")).strip():
            return None, "请先填写分析结论"
        if not str(entry.get("可视化产出", "")).strip():
            return None, "请先产出可视化结果"
        entry["status"] = "已报告"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已提交报告"

    def _request_review(self, entry: dict[str, Any]):
        entry["status"] = "待复核"
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已申请复核"

    def _stage(self, entry: dict[str, Any], values: dict[str, Any]):
        detail = night.build_detail(entry)
        existing = entry.get("比较草稿")
        if isinstance(existing, dict) and str(existing.get("状态") or "") in (night.STAGED, night.RETAINED):
            return None, "已有暂存草稿，请直接派发专项补查或保留草稿；不能重复暂存"
        if not detail["gates"]["can_stage"]:
            return None, detail["gates"]["stage_block_reason"]

        interval = detail["current_interval"] or {}
        low = night.as_int(values.get("暂存数量下限"))
        high = night.as_int(values.get("暂存数量上限"))
        if low is None or high is None:
            low, high = interval.get("low"), interval.get("high")
        if low is None or high is None:
            return None, "暂存比较需要至少一条可核区间或精确观测"
        if low > high:
            return None, "暂存区间下限不能大于上限"

        missing_segment = str(values.get("缺失时段") or detail["missing_segment"] or "").strip()
        baseline = detail["baseline"]
        trend = night.trend_text(low, high, baseline.get("count"))
        draft = {
            "状态": night.STAGED,
            "同夜归属": detail["night"],
            "暂存时间": datetime.now().isoformat(timespec="seconds"),
            "基线夜": baseline.get("night"),
            "基线数量": baseline.get("count"),
            "基线说明": baseline.get("label"),
            "数量区间": {"下限": low, "上限": high},
            "区间是否最终": low == high,
            "趋势": trend,
            "缺失时段": missing_segment,
            "派单编号": "",
            "来源观测": [item["id"] for item in detail["provisional"] + detail["qualified"]],
            "被排除的次日记录": [item["id"] for item in detail["excluded"]],
        }
        entry["比较草稿"] = draft
        entry["草稿状态"] = night.STAGED
        entry["同夜归属"] = entry.get("同夜归属") or detail["night"]
        entry["pending"] = True
        entry["abnormal"] = True
        message = (
            f"已暂存未定比较：{low} 到 {high} 只，基线 {baseline.get('count')} 只；"
            "区间不是最终值，核准前不能发布"
        )
        if missing_segment:
            message += f"；缺失时段「{missing_segment}」可派专项补查"
        return entry, message

    def _retain(self, entry: dict[str, Any]):
        draft = entry.get("比较草稿")
        if not isinstance(draft, dict):
            return None, "请先暂存比较草稿，再选择保留"
        if str(draft.get("状态") or "") not in (night.STAGED, night.RETAINED):
            return None, "草稿已派出或已进入回交，不能改为保留"
        draft["状态"] = night.RETAINED
        entry["草稿状态"] = night.RETAINED
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, (
            "比较草稿已保留；观测组此时不会接到新派单，核准前仍不能发布正式比较"
        )

    def _dispatch(self, entry: dict[str, Any], values: dict[str, Any]):
        night_key = str(entry.get("同夜归属") or "")
        draft = entry.get("比较草稿")
        if not isinstance(draft, dict):
            return None, "请先暂存比较草稿，再从原草稿提交缺失时段专项补查"
        if str(draft.get("状态") or "") not in (night.STAGED, night.RETAINED):
            return None, "草稿已派出或已进入回交，不能重复派单"
        if night.dispatch_target(night_key) is None:
            return None, "该夜没有可接单的同夜修订记录，专项补查无法派到观测组"
        segment = str(values.get("缺失时段") or draft.get("缺失时段") or "").strip()
        if not segment:
            return None, "草稿中没有缺失时段，不能派出专项补查"
        draft["缺失时段"] = segment
        night.create_dispatch(entry, draft, self.defer_after_commit)
        entry["pending"] = True
        entry["abnormal"] = False
        return entry, (
            f"已从原草稿派出专项补查，缺失时段「{segment}」；"
            "观测组需在行为观测补证待办中接领，回交只对应当夜缺失时段"
        )

    def _save_round(self, entry: dict[str, Any], values: dict[str, Any]):
        detail = night.build_detail(entry)
        if not detail["gates"]["has_valid_observation"]:
            return None, "没有任何有效观测，不能保存新一轮正式比较"
        if not detail["gates"]["can_save_new_round"]:
            return None, detail["gates"]["save_block_reason"]

        verified = night.verified_photos_for(detail["night"])
        photo = verified[-1]
        photo_count = night.as_int(photo.get("核查数量"))
        approved_revision = next(
            (
                row for row in night.observations_for(detail["night"])
                if str(row.get("记录类型") or "") in (night.SAME_NIGHT_REVISION, night.SPECIAL_RETURN)
                and str(row.get("status") or "") == "已审核"
                and str(row.get("补证状态") or "") == night.APPROVED
            ),
            None,
        )
        if approved_revision is None:
            return None, "同夜补证尚未重新审核通过，不能保存新一轮比较"
        reviewed_count = night.exact_count_of(approved_revision)
        if reviewed_count is None:
            return None, "重新审核的同夜观测没有单一精确数量，不能保存新一轮比较"
        if photo_count is not None and reviewed_count != photo_count:
            return None, (
                f"照片核准数量 {photo_count} 只与重新审核的同夜数量 {reviewed_count} 只不一致，"
                "请先核实后再保存"
            )
        if photo_count is None:
            photo_count = reviewed_count
        baseline = detail["baseline"]
        sources = [
            {
                "模块": night.OBS_MODULE,
                "id": approved_revision.get("id") if approved_revision else None,
                "记录类型": (approved_revision or {}).get("记录类型"),
                "备注": "同夜补证重新审核通过",
            },
            {
                "模块": night.PHOTO_MODULE,
                "id": photo.get("id"),
                "核查数量": photo_count,
                "备注": "照片核查同夜数量",
            },
        ]
        if isinstance(entry.get("比较草稿"), dict):
            sources.append({
                "模块": self.MODULE,
                "id": entry.get("id"),
                "备注": f"原草稿（{entry['比较草稿'].get('状态')}）",
                "草稿区间": entry["比较草稿"].get("数量区间"),
            })
        for ref in entry.get("对照记录") or []:
            row = store.find(self.MODULE, night.as_int(ref) or 0)
            if row is not None:
                sources.append({
                    "模块": self.MODULE,
                    "id": row.get("id"),
                    "备注": "此前已发表的对照",
                    "来源快照": (row.get("正式比较") or {}).get("同夜数量"),
                })

        formal = {
            "状态": "待核准",
            "核准状态": "未核准",
            "同夜归属": detail["night"],
            "同夜数量": reviewed_count,
            "基线夜": baseline.get("night"),
            "基线数量": baseline.get("count"),
            "趋势": night.trend_text(photo_count, photo_count, baseline.get("count")),
            "来源": sources,
            "保存时间": datetime.now().isoformat(timespec="seconds"),
            "说明": "照片核准同夜数量后，由重新审核的同夜观测保存的新一轮比较；核准前不能发布",
        }
        entry["正式比较"] = formal
        entry["核准"] = False
        entry["比较草稿"] = None
        entry["草稿状态"] = ""
        entry["status"] = "分析中"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["分析结论"] = str(values.get("分析结论") or entry.get("分析结论") or "")
        return entry, (
            f"已保存新一轮比较：同夜 {reviewed_count} 只，"
            f"{formal['趋势']}；含原来源（补证、照片、原草稿、已发表对照）。"
            "核准前不能发布正式比较"
        )

    def _approve(self, entry: dict[str, Any], values: dict[str, Any]):
        if not night.build_detail(entry)["gates"]["has_valid_observation"]:
            return None, "没有任何有效观测，不得核准该期正式比较"
        formal = night._formal(entry)
        if not isinstance(formal, dict):
            return None, "尚无待核准的新一轮比较"
        if str(formal.get("核准状态") or "") == night.APPROVED:
            return None, "正式比较已经核准"
        approver = str(values.get("核准人") or entry.get("分析人") or "").strip()
        if not approver:
            return None, "请填写核准人"
        formal["核准状态"] = night.APPROVED
        formal["状态"] = "已核准"
        formal["核准人"] = approver
        formal["核准时间"] = datetime.now().isoformat(timespec="seconds")
        entry["核准"] = True
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, (
            f"正式比较已核准（同夜 {formal.get('同夜数量')} 只）；"
            "核准后才能发布，是否派单不影响这一门槛"
        )

    def _publish(self, entry: dict[str, Any], values: dict[str, Any]):
        detail = night.build_detail(entry)
        formal = night._formal(entry)
        if not detail["gates"]["has_valid_observation"]:
            return None, "没有任何有效观测，不得生成该期正式结论"
        if not isinstance(formal, dict):
            return None, "尚未保存核准前的正式比较，不能发布"
        if str(formal.get("核准状态") or "") != night.APPROVED:
            return None, "正式比较尚未核准，不论是否派单都不能发布"
        if str(entry.get("status") or "") == "已报告":
            return None, "该期正式比较已经发布"
        formal = formal or {}
        snapshot = {
            "id": entry.get("id"),
            "分析主题": entry.get("分析主题"),
            "分析结论": str(values.get("分析结论") or entry.get("分析结论") or ""),
            "可视化产出": str(values.get("可视化产出") or entry.get("可视化产出") or ""),
            "同夜归属": detail["night"],
            "同夜数量": formal.get("同夜数量"),
            "基线数量": formal.get("基线数量"),
            "趋势": formal.get("趋势"),
            "来源": formal.get("来源"),
            "核对当时数据": {
                "有效观测": [item["id"] for item in detail["qualified"]],
                "暂存区间": detail["draft"].get("数量区间") if isinstance(detail["draft"], dict) else None,
                "排除的次日记录": [item["id"] for item in detail["excluded"]],
                "照片": [p.get("id") for p in detail["photos"]],
            },
            "发布时间": datetime.now().isoformat(timespec="seconds"),
            "来源": "本轮已发布快照",
        }
        snapshots = entry.get("历史快照")
        if isinstance(snapshots, list):
            snapshots.append(snapshot)
        else:
            entry["历史快照"] = [snapshot]
        formal["状态"] = "已发布"
        formal["发布核对"] = snapshot["核对当时数据"]
        if not str(entry.get("分析结论", "")).strip():
            entry["分析结论"] = snapshot["分析结论"]
        if not str(entry.get("可视化产出", "")).strip():
            entry["可视化产出"] = snapshot["可视化产出"]
        entry["status"] = "已报告"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["发布说明"] = "以当夜核准的精确数量发布，未使用次日计数，也未把区间当成最终值"
        return entry, (
            f"正式比较已发布：同夜 {formal.get('同夜数量')} 只；"
            "该快照保留了来源与当时数据，可分别回查"
        )

    # ── 登记 ──────────────────────────────────────────────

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
        rows.append(entry)
        return entry, []
