"""同夜观测续办：把行为观测的补证、照片核查与数据分析草稿串成一条可续办的链路。

核心约束（与业务口径一致）：
1. 被退回的原观测保留可查，但不再具备正式资格。
2. 同夜修订先形成“可核区间”（例如 17 到 24 只），区间不是最终值；区间跨过基线时
   只能给出“尚不能判断增减”。
3. 次日已审核计数不得代替同夜计数。
4. 没有真正可用的同夜观测时，不得生成该期正式结论。
5. 专项补查只能从原分析草稿中的缺失时段派出；只保留草稿时不产生派单。
6. 无论是否派单，正式比较都必须先核准才能发布。
"""
from __future__ import annotations

import re
from typing import Any, Callable

from app.store import store

OBS_MODULE = "behavior_observe"
ANALYSIS_MODULE = "data_analysis"
PHOTO_MODULE = "photo_archive"

NEXT_DAY = "次日新观察"
SAME_NIGHT_REVISION = "同夜修订"
SPECIAL_RETURN = "专项补查回交"
ORIGINAL = "同夜原观测"

STAGED = "暂存"
RETAINED = "已保留"
DISPATCHED = "已派单"
CLAIMED = "已接领"
RETURNED = "已回交"
NEW_ROUND = "新一轮比较已保存"
APPROVED = "已核准"
PUBLISHED = "已发布"


# ── 基础解析 ──────────────────────────────────────────────

def as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def parse_interval(value: Any) -> tuple[int, int] | None:
    """把「17-24」「17 到 24」「17~24 只」解析成闭区间。"""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        low, high = as_int(value[0]), as_int(value[1])
        if low is not None and high is not None:
            return (min(low, high), max(low, high))
    text = str(value or "").strip()
    if not text:
        return None
    numbers = re.findall(r"\d+", text)
    if not numbers:
        return None
    if len(numbers) >= 2:
        low, high = int(numbers[0]), int(numbers[1])
        return (min(low, high), max(low, high))
    exact = int(numbers[0])
    return (exact, exact)


def night_of(entry: dict[str, Any]) -> str:
    explicit = str(entry.get("同夜归属") or "").strip()
    if explicit:
        return explicit
    start = str(entry.get("起止时间") or entry.get("观测日期") or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", start)
    return match.group(1) if match else ""


def range_of(entry: dict[str, Any]) -> tuple[int, int] | None:
    low = as_int(entry.get("可核数量下限"))
    high = as_int(entry.get("可核数量上限"))
    if low is not None and high is not None:
        return (min(low, high), max(low, high))
    if entry.get("参与个体数") is not None:
        return parse_interval(entry.get("参与个体数"))
    return None


def exact_count_of(entry: dict[str, Any]) -> int | None:
    """只有明确单一数字才算“精确计数”。"""
    value = as_int(entry.get("参与个体数"))
    if value is not None:
        return value
    low = as_int(entry.get("可核数量下限"))
    high = as_int(entry.get("可核数量上限"))
    if low is not None and high is not None and low == high:
        return low
    return None


def is_next_day(entry: dict[str, Any]) -> bool:
    return str(entry.get("记录类型") or "").strip() == NEXT_DAY


def is_returned(entry: dict[str, Any]) -> bool:
    return str(entry.get("status") or "") == "待补充"


def is_provisional(entry: dict[str, Any]) -> bool:
    """区间已经登记、但还没有收紧成可核准的精确同夜计数。"""
    if is_next_day(entry) or is_returned(entry):
        return False
    interval = range_of(entry)
    if not interval or interval[0] == interval[1]:
        return False
    if str(entry.get("status") or "") != "已审核":
        return True
    # 已审核但区间仍未收紧：仅“已核准”的精确值才算正式资格
    return str(entry.get("补证状态") or "") != APPROVED


def is_formally_qualified(entry: dict[str, Any], night: str) -> bool:
    if is_next_day(entry):
        return False
    if night_of(entry) != night:
        return False
    if str(entry.get("status") or "") != "已审核":
        return False
    if str(entry.get("补证状态") or "") in ("待登记可核范围", "区间未完全审核"):
        return False
    return exact_count_of(entry) is not None


def observation_summary(entry: dict[str, Any]) -> dict[str, Any]:
    interval = range_of(entry)
    return {
        "id": entry.get("id"),
        "记录类型": entry.get("记录类型") or ORIGINAL,
        "同夜归属": night_of(entry),
        "参与个体数": entry.get("参与个体数"),
        "区间下限": interval[0] if interval else None,
        "区间上限": interval[1] if interval else None,
        "精确数量": exact_count_of(entry),
        "时段": entry.get("观测时段") or entry.get("起止时间"),
        "缺失时段": entry.get("缺失时段") or "",
        "status": entry.get("status"),
        "补证状态": entry.get("补证状态") or "",
        "审核说明": entry.get("审核说明") or "",
        "备注说明": entry.get("备注说明") or "",
        "关联原记录": entry.get("关联原记录"),
        "专项补查编号": entry.get("专项补查编号") or "",
        "派单状态": entry.get("派单状态") or "",
        "原记录保留": bool(entry.get("原记录保留")),
    }


# ── 记录查询 ──────────────────────────────────────────────

def observations_for(night: str) -> list[dict[str, Any]]:
    return [row for row in store.rows(OBS_MODULE) if night_of(row) == night]


def supplements_for(night: str) -> list[dict[str, Any]]:
    return [
        row for row in observations_for(night)
        if str(row.get("记录类型") or "") in (SAME_NIGHT_REVISION, SPECIAL_RETURN)
    ]


def original_records_for(night: str) -> list[dict[str, Any]]:
    return [
        row for row in observations_for(night)
        if str(row.get("记录类型") or ORIGINAL) == ORIGINAL
    ]


def next_day_records_for(night: str) -> list[dict[str, Any]]:
    """对照该当夜的次日新观察；它们可用于次日回查，但绝不能充当同夜计数。"""
    return [row for row in store.rows(OBS_MODULE) if is_next_day(row) and night_of(row) == night]


def photos_for(night: str) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(PHOTO_MODULE)
        if str(row.get("同夜归属") or "") == night
    ]


def verified_photos_for(night: str) -> list[dict[str, Any]]:
    return [
        row for row in photos_for(night)
        if str(row.get("核查状态") or "") == "已核准" and as_int(row.get("核查数量")) is not None
    ]


def previous_night(night: str) -> tuple[str, int | None]:
    """返回上一个同夜归属及数量（优先取分析记录里登记的基线）。"""
    qualified = [
        row for row in store.rows(OBS_MODULE)
        if night_of(row) < night and str(row.get("status") or "") == "已审核"
        and not is_next_day(row) and exact_count_of(row) is not None
        and str(row.get("记录类型") or ORIGINAL) == ORIGINAL
    ]
    qualified.sort(key=lambda row: (night_of(row), int(row.get("id", 0))), reverse=True)
    if not qualified:
        return "", None
    return night_of(qualified[0]), exact_count_of(qualified[0])


def baseline_for(entry: dict[str, Any]) -> dict[str, Any]:
    explicit_count = as_int(entry.get("比较基线数量"))
    explicit_night = str(entry.get("比较基线夜") or "").strip()
    night, prev_count = previous_night(night_of(entry))
    if explicit_count is not None:
        return {
            "night": explicit_night or night,
            "count": explicit_count,
            "source": "analysis",
            "label": f"前夜已核 {explicit_count} 只",
        }
    if prev_count is not None:
        return {
            "night": night,
            "count": prev_count,
            "source": "behavior_observe",
            "label": f"前夜已核 {prev_count} 只",
        }
    return {"night": explicit_night or night, "count": None, "source": "", "label": "尚无已核前夜基线"}


def trend_text(low: int | None, high: int | None, baseline: int | None) -> str:
    if low is None or baseline is None:
        return "尚无可比较的基线，不能判断增减"
    if high is None:
        high = low
    if low == high:
        if low > baseline:
            return f"增加 {low - baseline} 只"
        if low < baseline:
            return f"减少 {baseline - low} 只"
        return "与前夜持平"
    if low <= baseline <= high:
        return f"区间 {low} 到 {high} 只跨过基线 {baseline} 只，尚不能判断增减"
    if low > baseline:
        return f"区间 {low} 到 {high} 只整体高于基线 {baseline} 只，可能增加（仍未定）"
    return f"区间 {low} 到 {high} 只整体低于基线 {baseline} 只，可能减少（仍未定）"


def latest_last_check_photo(night: str) -> dict[str, Any] | None:
    photos = photos_for(night)
    photos.sort(key=lambda row: int(row.get("id", 0)))
    return photos[-1] if photos else None


def parse_fields(values: dict[str, Any], low_key: str, high_key: str) -> tuple[int, int] | None:
    """按字段名读取上下限；只在两个字段都给出时生效。"""
    low = as_int(values.get(low_key))
    high = as_int(values.get(high_key))
    if low is not None and high is not None:
        return (min(low, high), max(low, high))
    return None


def _draft_state(entry: dict[str, Any]) -> str:
    draft = entry.get("比较草稿")
    if isinstance(draft, dict):
        return str(draft.get("状态") or STAGED)
    return str(entry.get("草稿状态") or "")


def _formal(entry: dict[str, Any]) -> dict[str, Any] | None:
    value = entry.get("正式比较")
    return value if isinstance(value, dict) else None


def _history(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """历史正式材料：原分析记录所关联的已发表对照 + 本轮已发布快照。"""
    history: list[dict[str, Any]] = []
    refs = entry.get("对照记录") or []
    if isinstance(refs, list):
        for ref in refs:
            row = store.find(ANALYSIS_MODULE, as_int(ref) or 0)
            if row is not None:
                history.append({
                    "id": row.get("id"),
                    "snapshot_id": row.get("id"),
                    "分析主题": row.get("分析主题"),
                    "分析结论": row.get("分析结论"),
                    "可视化产出": row.get("可视化产出"),
                    "分析日期": row.get("分析日期"),
                    "status": row.get("status"),
                    "历史快照": row.get("历史快照") or {},
                    "来源": "已发表对照",
                })
    snapshots = entry.get("历史快照")
    if isinstance(snapshots, list):
        for item in snapshots:
            if isinstance(item, dict):
                history.append({**item, "snapshot_id": item.get("id"), "来源": item.get("来源") or "本轮历史快照"})
    elif isinstance(snapshots, dict) and snapshots:
        history.append({**snapshots, "snapshot_id": snapshots.get("id"), "来源": "本轮历史快照"})
    return history


def build_detail(entry: dict[str, Any]) -> dict[str, Any]:
    night = night_of(entry)
    baseline = baseline_for(entry)
    obs = observations_for(night)

    qualified = [row for row in obs if is_formally_qualified(row, night)]
    provisional = [row for row in obs if is_provisional(row)]
    referenced_originals = {
        as_int(supp.get("关联原记录"))
        for supp in supplements_for(night)
        if as_int(supp.get("关联原记录")) is not None
    }
    retained = [
        row for row in obs
        if is_returned(row) or (
            str(row.get("记录类型") or ORIGINAL) == ORIGINAL
            and as_int(row.get("id")) in referenced_originals
            and all(row.get("id") != item.get("id") for item in qualified)
        )
    ]
    excluded_next = [row for row in next_day_records_for(night) if str(row.get("status") or "") == "已审核"]
    photos = photos_for(night)
    verified_photos = verified_photos_for(night)

    draft = entry.get("比较草稿") if isinstance(entry.get("比较草稿"), dict) else None
    draft_state = _draft_state(entry)

    latest_provisional = provisional[-1] if provisional else None
    current_interval = range_of(latest_provisional) if latest_provisional else None
    current_exact = None
    if qualified:
        current_exact = exact_count_of(qualified[-1])
    if current_interval is None and isinstance(draft, dict) and draft.get("数量区间"):
        interval = draft["数量区间"]
        low = as_int(interval.get("下限"))
        high = as_int(interval.get("上限"))
        if low is not None and high is not None:
            current_interval = (low, high)
    if current_interval is None and current_exact is not None:
        current_interval = (current_exact, current_exact)

    current_trend = trend_text(
        current_interval[0] if current_interval else None,
        current_interval[1] if current_interval else None,
        baseline.get("count"),
    )

    formal = _formal(entry)
    approved = bool(entry.get("核准")) or (
        isinstance(formal, dict) and str(formal.get("核准状态") or "") == APPROVED
    )

    missing_segment = ""
    if isinstance(draft, dict):
        missing_segment = str(draft.get("缺失时段") or "")
    if not missing_segment and latest_provisional is not None:
        missing_segment = str(latest_provisional.get("缺失时段") or "")

    has_valid = bool(qualified)
    can_stage = bool(provisional or qualified)
    stage_reason = ""
    if not can_stage:
        stage_reason = "没有任何有效观测，无法暂存比较"
    can_dispatch = bool(
        isinstance(draft, dict)
        and draft_state in (STAGED, RETAINED)
        and missing_segment
    )
    if isinstance(draft, dict) and draft_state == DISPATCHED:
        can_dispatch = False
    can_retain = bool(isinstance(draft, dict) and draft_state in (STAGED, RETAINED))
    dispatch_reason = ""
    if not isinstance(draft, dict):
        dispatch_reason = "请先暂存比较草稿，再从原草稿提交缺失时段专项补查"
    elif draft_state not in (STAGED, RETAINED):
        dispatch_reason = "草稿已派出或已进入回交，不能重复派单"
    elif not missing_segment:
        dispatch_reason = "草稿中尚无缺失时段，不能派出专项补查"

    photo_ready = bool(verified_photos)
    final_review_ready = any(
        str(row.get("记录类型") or "") in (SAME_NIGHT_REVISION, SPECIAL_RETURN)
        and str(row.get("status") or "") == "已审核"
        and str(row.get("补证状态") or "") == APPROVED
        for row in obs
    )
    can_save_new_round = bool(photo_ready and final_review_ready)
    save_reason = ""
    if not photo_ready:
        save_reason = "照片尚未核准同夜数量，不能保存新一轮比较"
    elif not final_review_ready:
        save_reason = "同夜补证尚未重新审核通过，不能保存新一轮比较"

    can_approve = bool(isinstance(formal, dict)) and not approved
    approval_reason = "" if can_approve else (
        "尚无待核准的新一轮比较" if not isinstance(formal, dict) else "正式比较已经核准"
    )

    can_publish = bool(
        isinstance(formal, dict) and approved
        and str(entry.get("status") or "") != "已报告"
    )
    publish_reason = ""
    if not has_valid:
        publish_reason = "没有任何有效观测，不得生成该期正式结论"
    elif not isinstance(formal, dict):
        publish_reason = "尚未保存核准前的正式比较，不能发布"
    elif not approved:
        publish_reason = "正式比较尚未核准，不论是否派单都不能发布"
    elif str(entry.get("status") or "") == "已报告":
        publish_reason = "该期正式比较已经发布"

    materials = []
    for row in qualified:
        materials.append({**observation_summary(row), "可用范围": ["正式比较", "新一轮比较来源"]})
    for row in provisional:
        materials.append({**observation_summary(row), "可用范围": ["仅可暂存比较；区间不是最终值"]})
    for row in retained:
        used = "原记录保留，仅供回查；退回后不再具备正式资格"
        materials.append({**observation_summary(row), "可用范围": [used]})
    for row in excluded_next:
        materials.append({
            **observation_summary(row),
            "可用范围": ["仅供次日独立回查；次日已审核计数不能用于同夜"],
        })
    for photo in photos:
        materials.append({
            "id": photo.get("id"),
            "记录类型": "照片核查",
            "同夜归属": photo.get("同夜归属"),
            "时段": photo.get("拍摄时间"),
            "核查数量": photo.get("核查数量"),
            "status": photo.get("status"),
            "核查状态": photo.get("核查状态") or "待核查",
            "可用范围": (
                ["作为同夜正式来源"] if str(photo.get("核查状态") or "") == "已核准"
                else ["待照片核查同夜数量"]
            ),
            "核查人": photo.get("核查人"),
            "备注说明": photo.get("备注说明"),
        })

    save_options = []
    if can_stage and not isinstance(draft, dict):
        save_options.append("暂存比较（区间未完全审核，不是最终值）")
    if can_dispatch:
        save_options.append("派发专项补查（仅当夜缺失时段）")
    elif can_retain and not (isinstance(draft, dict) and draft.get("派单编号")):
        save_options.append("保留草稿（此时不会派单）")
    if can_save_new_round:
        save_options.append("保存新一轮比较（含原来源）")
    if can_approve:
        save_options.append("核准正式比较（核准前不能发布）")
    if can_publish:
        save_options.append("发布正式比较（已核准）")

    return {
        "entry": entry,
        "analysis_id": entry.get("id"),
        "night": night,
        "baseline": baseline,
        "qualified": [observation_summary(row) for row in qualified],
        "provisional": [observation_summary(row) for row in provisional],
        "retained": [observation_summary(row) for row in retained],
        "excluded": [observation_summary(row) for row in excluded_next],
        "photos": [
            {
                "id": photo.get("id"),
                "拍摄对象": photo.get("拍摄对象"),
                "拍摄时间": photo.get("拍摄时间"),
                "同夜归属": photo.get("同夜归属"),
                "核查数量": photo.get("核查数量"),
                "核查状态": photo.get("核查状态") or "待核查",
                "核查人": photo.get("核查人"),
                "备注说明": photo.get("备注说明"),
            }
            for photo in photos
        ],
        "materials": materials,
        "current_interval": {
            "low": current_interval[0],
            "high": current_interval[1],
            "is_final": bool(current_interval and current_interval[0] == current_interval[1]),
        } if current_interval else None,
        "current_trend": current_trend,
        "draft": draft,
        "draft_state": draft_state,
        "formal_comparison": formal,
        "approved": approved,
        "missing_segment": missing_segment,
        "gates": {
            "has_valid_observation": has_valid,
            "formal_conclusion_allowed": has_valid,
            "can_stage": can_stage,
            "stage_block_reason": stage_reason,
            "can_dispatch": can_dispatch,
            "dispatch_block_reason": dispatch_reason,
            "can_retain": can_retain,
            "can_save_new_round": can_save_new_round,
            "save_block_reason": save_reason,
            "can_approve": can_approve,
            "approval_block_reason": approval_reason,
            "can_publish": can_publish,
            "publish_block_reason": publish_reason,
        },
        "save_options": save_options,
        "history": _history(entry),
    }


def find_analysis_by_night(night: str) -> dict[str, Any] | None:
    for row in store.rows(ANALYSIS_MODULE):
        if night_of(row) == night:
            return row
    return None


def set_draft_state(analysis: dict[str, Any] | None, state: str) -> None:
    if analysis is None:
        return
    draft = analysis.get("比较草稿")
    if isinstance(draft, dict):
        draft["状态"] = state
    analysis["草稿状态"] = state


def create_dispatch(analysis: dict[str, Any], draft: dict[str, Any],
                    defer: Callable[[Callable[[], None]], None]) -> str:
    """从原草稿的缺失时段生成一条行为观测补证待办。

    行为观测是另一个模块，写它必须等数据分析模块的事务提交之后再做。
    """
    night = night_of(analysis)
    code = _next_dispatch_code(night)

    def _write() -> None:
        with store.edit(OBS_MODULE):
            target = dispatch_target(night)
            if target is None:
                raise ValueError("没有找到该夜的同夜修订记录，专项补查无法挂到观测组待办")
            target["派单状态"] = "待接领"
            target["专项补查编号"] = code
            target["专项补查来源分析"] = analysis.get("id")
            target["专项补查缺失时段"] = draft.get("缺失时段") or target.get("缺失时段") or ""
            target["专项补查要求"] = "只补查当夜缺失时段，不得用次日观察替代"

    draft["派单编号"] = code
    draft["状态"] = DISPATCHED
    analysis["草稿状态"] = DISPATCHED
    defer(_write)
    return code


def dispatch_target(night: str) -> dict[str, Any] | None:
    """专项补查要挂到的同夜修订记录。"""
    target = None
    for row in store.rows(OBS_MODULE):
        if str(row.get("记录类型") or "") == SAME_NIGHT_REVISION and night_of(row) == night:
            target = row
    return target


def _next_dispatch_code(night: str) -> str:
    sequence = sum(
        1 for row in store.rows(OBS_MODULE)
        if str(row.get("专项补查编号") or "").startswith(f"ZX-{night}")
    ) + 1
    return f"ZX-{night}-{sequence:02d}"
