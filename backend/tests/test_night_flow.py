"""同夜续办链路的领域测试（unittest，不依赖 HTTP 客户端）。

每个用例使用独立的临时 SQLite 库，验证：
- 退回 + 迟到更正的位置：原记录保留、区间不是最终值、次日不能代替同夜；
- 草稿保留不产生派单，派单后才出现在观测组待办；
- 核准前不能发布，核准后发布保留历史快照；
- 没有任何有效观测时不能生成正式结论。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("WORKBENCH_DB", str(Path(tempfile.gettempdir()) / "night-flow-bootstrap.sqlite3"))

from app.seed import SEED_ROWS  # noqa: E402
from app.services import service_for  # noqa: E402
from app.services import night_analysis as night  # noqa: E402
from app.store import store  # noqa: E402


def reset_db() -> None:
    store.path = Path(tempfile.gettempdir()) / f"night-flow-{uuid.uuid4().hex}.sqlite3"
    store.path.parent.mkdir(parents=True, exist_ok=True)
    with closing(store.connect()) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)")
        db.executemany(
            "INSERT OR IGNORE INTO modules VALUES (?,?)",
            [(name, __import__("json").dumps(rows, ensure_ascii=False)) for name, rows in SEED_ROWS.items()],
        )


def act(module: str, entry_id: int, action: str, values: dict | None = None):
    service = service_for(module)
    assert service is not None
    return service.run_action(entry_id, action, values or {})


class NightFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_db()

    # ── 初始状态 ─────────────────────────────────────────

    def test_seeded_gap_is_visible_and_not_final(self):
        detail = night.build_detail(store.find("data_analysis", 7))
        self.assertEqual(detail["night"], "2026-05-20")
        self.assertEqual(detail["baseline"]["count"], 20)
        self.assertEqual(detail["qualified"], [])
        self.assertFalse(detail["gates"]["has_valid_observation"])
        self.assertEqual(detail["current_interval"], {"low": 17, "high": 24, "is_final": False})
        self.assertIn("尚不能判断增减", detail["current_trend"])
        self.assertFalse(detail["gates"]["can_publish"])
        self.assertIn("不得生成该期正式结论", detail["gates"]["publish_block_reason"])
        # 原记录保留可查，但已被排除在正式资格之外
        retained_ids = {row["id"] for row in detail["retained"]}
        self.assertIn(9, retained_ids)
        # 次日记录只能回查
        self.assertEqual([row["id"] for row in detail["excluded"]], [11])
        # 此前已发表对照仍可回查
        self.assertEqual({row["id"] for row in detail["history"]}, {1, 3, 6})

    def test_next_day_cannot_replace_same_night(self):
        detail = night.build_detail(store.find("data_analysis", 7))
        next_day = next(row for row in detail["excluded"] if row["id"] == 11)
        self.assertEqual(next_day["精确数量"], 31)
        ok, message = act("behavior_observe", 11, "审核通过")
        self.assertTrue(ok)
        self.assertIn("不能用于同夜", message)
        detail = night.build_detail(store.find("data_analysis", 7))
        self.assertEqual(detail["qualified"], [])
        self.assertFalse(detail["gates"]["has_valid_observation"])

    def test_returned_original_keeps_reviewable_contrast(self):
        detail = night.build_detail(store.find("data_analysis", 7))
        retained = next(row for row in detail["retained"] if row["id"] == 9)
        self.assertTrue(retained["原记录保留"])
        self.assertEqual(retained["status"], "待补充")
        self.assertEqual(retained["精确数量"], 26)
        # 原记录仍在行为观测列表中（可打开回查），但不再具备正式资格
        self.assertIsNotNone(store.find("behavior_observe", 9))
        self.assertNotIn(9, [row["id"] for row in detail["qualified"]])
        # 此前已发表的对照仍能分别回查当时数据
        analysis_history = next(row for row in detail["history"] if row["id"] == 1)
        self.assertEqual(analysis_history["来源"], "已发表对照")
        self.assertEqual(analysis_history["分析结论"], "栖息地质量下降区域迁徙速度加快15%")

    def test_wide_range_cannot_be_approved_as_formal(self):
        ok, message = act("behavior_observe", 10, "审核通过")
        self.assertFalse(ok)
        self.assertIn("17 到 24", message)
        self.assertIn("尚未收紧", message)
        detail = night.build_detail(store.find("data_analysis", 7))
        self.assertEqual(detail["qualified"], [])

    # ── 草稿 / 保留 / 派单 ───────────────────────────────

    def test_reviewer_keeps_original_and_next_day_notes(self):
        ok, message = act(
            "behavior_observe", 10, "登记同夜可核范围",
            {"可核数量范围": "17 到 24", "缺失时段": "2026-05-20 23:30-2026-05-21 01:00"},
        )
        self.assertTrue(ok, message)
        revision = store.find("behavior_observe", 10)
        self.assertEqual((revision["可核数量下限"], revision["可核数量上限"]), (17, 24))
        self.assertEqual(revision["补证状态"], "区间未完全审核")
        original = store.find("behavior_observe", 9)
        self.assertTrue(original["原记录保留"])
        self.assertEqual(original["status"], "待补充")
        next_day = store.find("behavior_observe", 11)
        self.assertEqual(next_day["记录类型"], "次日新观察")
        self.assertIn("仅用于次日独立回查", next_day["备注说明"])

    def test_retain_then_dispatch_creates_observer_task(self):
        service = service_for("data_analysis")

        ok, message = act("data_analysis", 7, "暂存比较", {})
        self.assertTrue(ok, message)
        analysis = store.find("data_analysis", 7)
        self.assertIn("尚不能判断增减", analysis["比较草稿"]["趋势"])
        self.assertFalse(analysis["比较草稿"]["区间是否最终"])

        ok, _ = act("data_analysis", 7, "保留草稿", {})
        self.assertTrue(ok, _)
        tasks = service_for("behavior_observe").supplement_workbench()["special_tasks"]
        self.assertEqual(tasks, [])  # 只保留草稿，观测组不会接到新派单

        ok, message = act("data_analysis", 7, "派发专项补查", {})
        self.assertTrue(ok)
        tasks = service_for("behavior_observe").supplement_workbench()["special_tasks"]
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["派单状态"], "待接领")
        self.assertEqual(tasks[0]["缺失时段"], "2026-05-20 23:30-2026-05-21 01:00")
        detail = night.build_detail(store.find("data_analysis", 7))
        self.assertEqual(detail["draft_state"], night.DISPATCHED)
        self.assertFalse(detail["gates"]["can_dispatch"])

        self.assertFalse(analysis["核准"])

    def test_special_return_only_accepts_missing_segment(self):
        act("data_analysis", 7, "暂存比较", {})
        act("data_analysis", 7, "派发专项补查", {})
        ok, message = act("behavior_observe", 10, "接领专项补查", {})
        self.assertTrue(ok, message)
        self.assertIn("缺失时段", message)

        ok, message = act(
            "behavior_observe", 10, "回交专项补查",
            {"回交时段": "2026-05-21 20:00-2026-05-22 04:00", "补查结果": "次日 31 只"},
        )
        self.assertFalse(ok)
        self.assertIn("只能回交缺失时段", message)

        ok, message = act(
            "behavior_observe", 10, "回交专项补查",
            {"回交时段": "2026-05-20 23:30-2026-05-21 01:00", "补查结果": "缺失时段红外影像复核"},
        )
        self.assertTrue(ok)
        self.assertIn("核准前不能发布", message)

    # ── 照片核准后保存并发布新一轮 ───────────────────────

    def test_photo_verify_then_review_then_publish(self):
        # 早期已经完成的正式材料保持原样，可分别回查
        early = store.find("data_analysis", 1)
        early_before = dict(early)
        ok, message = act(
            "photo_archive", 7, "核准同夜数量",
            {"核查数量": "19", "核查人": "李雪茹"},
        )
        self.assertTrue(ok, message)
        self.assertEqual(store.find("photo_archive", 7)["核查数量"], 19)

        ok, message = act(
            "behavior_observe", 10, "审核通过",
            {"核准数量": "19", "审核结论": "照片把同夜数量核为 19 只"},
        )
        self.assertTrue(ok, message)
        revision = store.find("behavior_observe", 10)
        self.assertEqual(revision["补证状态"], night.APPROVED)
        self.assertEqual(night.exact_count_of(revision), 19)

        detail = night.build_detail(store.find("data_analysis", 7))
        self.assertEqual(detail["qualified"][0]["精确数量"], 19)
        self.assertEqual(detail["current_trend"], "减少 1 只")

        ok, message = act("data_analysis", 7, "暂存比较", {})
        self.assertTrue(ok, message)
        ok, message = act("data_analysis", 7, "保存新一轮比较", {})
        self.assertTrue(ok, message)
        formal = store.find("data_analysis", 7)["正式比较"]
        self.assertEqual(formal["同夜数量"], 19)
        self.assertEqual(formal["核准状态"], "未核准")
        self.assertIn("data_analysis", [s["模块"] for s in formal["来源"]])
        self.assertIn("photo_archive", [s["模块"] for s in formal["来源"]])
        self.assertIn("behavior_observe", [s["模块"] for s in formal["来源"]])
        self.assertIn(1, [s["id"] for s in formal["来源"]])

        # 核准前不能发布
        ok, message = act("data_analysis", 7, "发布正式比较", {})
        self.assertFalse(ok)
        self.assertIn("尚未核准", message)

        ok, message = act("data_analysis", 7, "核准正式比较", {"核准人": "李雪茹"})
        self.assertTrue(ok, message)
        ok, message = act("data_analysis", 7, "发布正式比较", {})
        self.assertTrue(ok, message)
        entry = store.find("data_analysis", 7)
        self.assertEqual(entry["status"], "已报告")
        snapshot = entry["历史快照"][-1]
        self.assertEqual(snapshot["同夜数量"], 19)
        self.assertEqual(snapshot["核对当时数据"]["排除的次日记录"], [11])
        self.assertEqual(snapshot["来源"], "本轮已发布快照")
        self.assertEqual(store.find("data_analysis", 1), early_before)

    def test_formal_conclusion_blocked_without_valid_observation(self):
        ok, message = act("data_analysis", 7, "提交报告", {})
        self.assertFalse(ok)
        self.assertIn("没有", message)
        ok, message = act("data_analysis", 7, "保存新一轮比较", {})
        self.assertFalse(ok)
        self.assertIn("没有任何有效观测", message)
        ok, message = act("data_analysis", 7, "核准正式比较", {"核准人": "李雪茹"})
        self.assertFalse(ok)
        self.assertIn("没有任何有效观测", message)
        entry = store.find("data_analysis", 7)
        self.assertEqual(entry["status"], "分析中")
        self.assertIsNone(entry["正式比较"])

    def test_photo_and_review_count_must_match(self):
        act("photo_archive", 7, "核准同夜数量", {"核查数量": "19", "核查人": "李雪茹"})
        ok, message = act(
            "behavior_observe", 10, "审核通过",
            {"核准数量": "21", "审核结论": "人工复核"},
        )
        self.assertTrue(ok, message)
        ok, message = act("data_analysis", 7, "保存新一轮比较", {})
        self.assertFalse(ok)
        self.assertIn("不一致", message)
        self.assertIsNone(store.find("data_analysis", 7)["正式比较"])

    def test_publish_blocked_even_after_dispatch_without_approval(self):
        act("data_analysis", 7, "暂存比较", {})
        act("data_analysis", 7, "派发专项补查", {})
        ok, message = act("data_analysis", 7, "发布正式比较", {})
        self.assertFalse(ok)
        self.assertIn("不得生成该期正式结论", message)


if __name__ == "__main__":
    unittest.main()
