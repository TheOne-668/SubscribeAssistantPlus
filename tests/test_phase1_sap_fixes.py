# -*- coding: utf-8 -*-
"""Phase 1 专项回归（SubscribeAssistantPlus v1.0.7）。

覆盖：
1. P1-SAP-1：parse_date 兼容豆瓣后缀、老电影不误判 pre_air、用户手动 S→R 写 48h 防打回窗口
2. P1-SAP-2：mark_active 绝不覆盖 S 暂停态、系统暂停保留在途 transfer_pending、3h 兜底安全超时
3. P1-SAP-3（R-08）：priority_baselines 种子 URL/passkey 做 sha256 脱敏并兼容存量键回滚
"""
import importlib.util
import logging
import pathlib
import sys
import time
import types
import unittest
from datetime import date, datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins.v3" / "subscribeassistantplus"


def _mod(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def _install_stubs():
    logger = logging.getLogger("sap-p1-test")
    _mod("app")
    _mod("app.sdk")
    _mod("app.sdk.logging", logger=logger)
    _mod("app.sdk.media", MediaInfo=object)
    _mod("app.schemas")
    _mod("app.schemas.event", SubscribeEpisodesRefreshEventData=object)
    _mod("app.schemas.types",
         MediaType=types.SimpleNamespace(MOVIE="movie", TV="tv"),
         MediaSource=types.SimpleNamespace(Douban="douban", TMDB="themoviedb"))
    class FakeSubscribeChain:
        @staticmethod
        def get_episode_priority(sub):
            return dict(getattr(sub, "episode_priority", None) or {})
        def refresh_subscribe_progress(self, *a, **k):
            pass
    _mod("app.chain")
    _mod("app.chain.subscribe", SubscribeChain=FakeSubscribeChain)

    _mod("sap_p1")
    _mod("sap_p1.shared")
    _mod("sap_p1.shared.subscribe",
         format_subscribe=lambda s: getattr(s, "name", str(getattr(s, "id", "?"))),
         format_subscribe_label=lambda s=None, subscribe_id=None: str(subscribe_id or getattr(s, "id", "?")),
         is_full_best_version_subscribe=lambda s: False,
         is_tv_episode_best_version_subscribe=lambda s: False,
         load_chain_subscription=lambda c, s: None,
         pending_subscription_episodes=lambda s: [1],
         resolve_subscribe_media_type=lambda s: getattr(s, "type", "movie"),
         subscribe_from_source=lambda x: x,
         subscribe_tmdb_id=lambda s: 12345)
    _mod("sap_p1.shared.update",
         update_subscribe=lambda oper, sid, payload: oper.update(sid, payload))
    _mod("sap_p1.shared.log", detail=lambda *a, **kw: None)
    _mod("sap_p1.engine")
    _mod("sap_p1.engine.signals", last_aired_episode=lambda eps: None)

    class PauseRecord:
        def __init__(self, reason="", since=0.0, detail=""):
            self.reason = reason
            self.since = since
            self.detail = detail

    _mod("sap_p1.engine.types", CompletionSignal=object, PauseRecord=PauseRecord)
    _mod("sap_p1.pause")
    _mod("sap_p1.pending")
    _mod("sap_p1.lifecycle")
    _mod("sap_p1.best_version")
    return PauseRecord


PauseRecord = _install_stubs()
media_mod = _load("sap_p1.shared.media", PLUGIN / "shared" / "media.py")
airing_mod = _load("sap_p1.pause.airing", PLUGIN / "pause" / "airing.py")
pause_mod = _load("sap_p1.pause.manager", PLUGIN / "pause" / "manager.py")
state_mod = _load("sap_p1.pending.state", PLUGIN / "pending" / "state.py")
coord_mod = _load("sap_p1.lifecycle.coordinator", PLUGIN / "lifecycle" / "coordinator.py")
prio_mod = _load("sap_p1.best_version.priority", PLUGIN / "best_version" / "priority.py")


class FakeOper:
    def __init__(self, sub):
        self.sub = sub
        self.updates = []

    def get(self, sid):
        return self.sub if sid == self.sub.id else None

    def list(self, **kw):
        return [self.sub]

    def update(self, sid, payload):
        self.updates.append((sid, dict(payload)))
        for k, v in payload.items():
            setattr(self.sub, k, v)
        return self.sub


class Phase1SapFixesTest(unittest.TestCase):
    def setUp(self):
        self.store = {}

        def read(key):
            return self.store.get(key) or {}

        def update(key, updater):
            data = updater(self.store.get(key) or {})
            self.store[key] = data
            return data

        self.read, self.update = read, update

    def test_parse_date_handles_douban_and_datetime(self):
        self.assertEqual(media_mod.parse_date("2016-07-08(中国大陆)"), date(2016, 7, 8))
        self.assertEqual(media_mod.parse_date("2025-12-20 08:30:00"), date(2025, 12, 20))
        self.assertEqual(media_mod.parse_date(date(2020, 1, 2)), date(2020, 1, 2))
        self.assertEqual(media_mod.parse_date(datetime(2021, 3, 4, 5, 6)), date(2021, 3, 4))
        self.assertIsNone(media_mod.parse_date("未知日期"))

    def test_check_pre_air_does_not_pause_old_movie_missing_release_date(self):
        checker = airing_mod.AiringPauseChecker(
            pause_days=3, evidence_pipeline=None, movie_air_days=7)
        # 《大鱼海棠》2016：缺少精确 release_date，但有历史年份 2016 -> 不应暂停
        sub_old = types.SimpleNamespace(id=1, name="大鱼海棠", type="movie", year="2016", note=None, last_update=None)
        mi_old = types.SimpleNamespace(release_date="", year="2016")
        self.assertIsNone(checker.check_pre_air(sub_old, mi_old, as_of=date(2026, 12, 20)))

        # 已有活跃记录的电影 -> 不应暂停
        sub_active = types.SimpleNamespace(id=2, name="某电影", type="movie", year="2026", note=[1], last_update=None)
        mi_active = types.SimpleNamespace(release_date="", year="2026")
        self.assertIsNone(checker.check_pre_air(sub_active, mi_active, as_of=date(2026, 12, 20)))

        # 真正未上映且无年份的新片 -> 保持 pre_air 暂停
        sub_unknown = types.SimpleNamespace(id=3, name="未来片", type="movie", year="", note=None, last_update=None)
        mi_unknown = types.SimpleNamespace(release_date="", year="")
        rec = checker.check_pre_air(sub_unknown, mi_unknown, as_of=date(2026, 12, 20))
        self.assertIsNotNone(rec)
        self.assertEqual(rec.reason, "pre_air")

    def test_manual_resume_writes_48h_guard(self):
        sub = types.SimpleNamespace(id=10, name="大鱼海棠", state="R")
        oper = FakeOper(sub)
        pm = pause_mod.PauseManager(self.read, self.update, subscribe_oper=oper)
        pstate = state_mod.PendingStateCoordinator(self.read, self.update, subscribe_oper=oper)
        coord = coord_mod.SubscribeLifecycleCoordinator(
            config=types.SimpleNamespace(pending_enhanced_enabled=True),
            subscribe_oper=oper, pause_manager=pm, pending_judge=None, pending_state=pstate)

        # 插件按 pre_air 暂停
        self.assertTrue(pm.pause(sub, PauseRecord(reason="pre_air", detail="测试"), notify=False))
        self.assertEqual(sub.state, "S")

        # 用户手动把 S 改为 R
        sub.state = "R"
        coord.handle_subscribe_modified_state_change(sub, old_state="S", new_state="R")
        # 48h 内同原因 pre_air 不应再次把订阅打回 S
        self.assertFalse(pm.pause(sub, PauseRecord(reason="pre_air", detail="再次触发"), notify=False))
        self.assertEqual(sub.state, "R")

    def test_pending_mark_active_refuses_paused_and_system_pause_preserves_transfer(self):
        sub = types.SimpleNamespace(id=20, name="测试剧", state="S")
        oper = FakeOper(sub)
        pstate = state_mod.PendingStateCoordinator(self.read, self.update, subscribe_oper=oper)

        # 1) S 态绝不被 mark_active 覆盖为 P
        self.assertFalse(pstate.mark_active(sub, source="download_pending", reason="下载"))
        self.assertEqual(sub.state, "S")

        # 2) 对象陈旧 state="R" 但 DB 已是 "S"（TOCTOU）也不覆盖
        stale_sub = types.SimpleNamespace(id=20, name="测试剧", state="R")
        self.assertFalse(pstate.mark_active(stale_sub, source="transfer_pending", reason="转存"))
        self.assertEqual(oper.sub.state, "S")

        # 3) R 态登记 transfer_pending + download_pending -> 系统暂停覆盖时保留 transfer_pending
        sub.state = "R"
        pstate.mark_active(sub, source="transfer_pending", reason="转存待入库", meta={"episodes": [1]})
        pstate.mark_active(sub, source="download_pending", reason="下载中")
        self.assertEqual(sub.state, "P")
        pstate.clear_for_pause(sub, reason="暂停覆盖：airing_gap")
        sources_after = self.store["subscribes"]["20"]["pending_sources"]
        self.assertIn("transfer_pending", sources_after)
        self.assertNotIn("download_pending", sources_after)

        # 4) 外部手动暂停清空全部来源
        sub.state = "P"
        self.store["subscribes"]["20"]["state"] = "P"
        pstate.clear_for_pause(sub, reason="暂停覆盖：external")
        self.assertEqual(self.store["subscribes"]["20"]["pending_sources"], {})

    def test_priority_baselines_hash_passkey_urls_and_rollback(self):
        sub = types.SimpleNamespace(id=30, name="洗版电影", type="movie", current_priority=50)
        oper = FakeOper(sub)
        pm = prio_mod.PriorityManager(self.read, self.update, subscribe_oper=oper)
        secret_url = "https://tracker.example/download.php?id=999&passkey=SUPER_SECRET_KEY_123456"

        # 预置一条存量明文键
        self.store["subscribes"] = {
            "30": {"priority_baselines": {
                "https://old.example/dl?passkey=OLD_LEAK_999": {
                    "episode_priority_baseline": {}, "contributed_priority": 60, "current_priority_baseline": 10
                }
            }}
        }
        pm.capture_torrent_baseline(sub, secret_url, [], contributed_priority=80)
        stored_keys = list(self.store["subscribes"]["30"]["priority_baselines"].keys())
        for k in stored_keys:
            self.assertNotIn("SUPER_SECRET_KEY_123456", k)
            self.assertNotIn("OLD_LEAK_999", k)
            self.assertTrue(k.startswith("sha256:"), k)

        # 回滚仍能精确命中新哈希键并恢复 current_priority
        sub.current_priority = 80
        pm.rollback_torrent(sub, secret_url)
        self.assertEqual(sub.current_priority, 50)
        self.assertNotIn(prio_mod.PriorityManager._normalize_torrent_key(secret_url),
                         self.store["subscribes"]["30"]["priority_baselines"])


if __name__ == "__main__":
    unittest.main()
