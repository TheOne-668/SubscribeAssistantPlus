# -*- coding: utf-8 -*-
"""v1.0.5 转存待定来源 transfer_pending 回归测试（哥哥 2026-12-20 批准）。

无 MoviePilot 运行时：桩掉 app.* 与共享模块后按包结构加载真实
pending/state.py、lifecycle/coordinator.py、events.py。
覆盖：登记进 P、多来源不误释放、孤儿恢复不打回、暂停不覆盖、事件路由。
"""
import importlib.util
import logging
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins.v3" / "subscribeassistantplus"


def _mod(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def install_stubs():
    logger = logging.getLogger("sap-test")
    _mod("app")
    _mod("app.sdk")
    _mod("app.sdk.logging", logger=logger)
    _mod("app.sdk.media", MediaInfo=object)
    _mod("app.schemas")
    _mod("app.schemas.event", SubscribeEpisodesRefreshEventData=object)
    _mod("app.schemas.types",
         MediaType=types.SimpleNamespace(MOVIE="movie", TV="tv"))
    _mod("sap")
    _mod("sap.shared")
    _mod("sap.shared.subscribe",
         format_subscribe=lambda s: s.name,
         format_subscribe_label=lambda s=None, subscribe_id=None: str(subscribe_id),
         is_full_best_version_subscribe=lambda s: False,
         is_tv_episode_best_version_subscribe=lambda s: False,
         resolve_subscribe_media_type=lambda s: "tv",
         subscribe_from_source=lambda x: x,
         subscribe_tmdb_id=lambda s: 12345)
    _mod("sap.shared.update",
         update_subscribe=lambda oper, sid, payload: oper.update(sid, payload))
    _mod("sap.shared.log", detail=lambda *a, **kw: None)
    _mod("sap.engine")
    _mod("sap.engine.signals", last_aired_episode=lambda eps: None)
    _mod("sap.engine.types", PauseRecord=object)
    _mod("sap.pending")
    _mod("sap.lifecycle")


install_stubs()
state_mod = _load("sap.pending.state", PLUGIN / "pending" / "state.py")
coord_mod = _load("sap.lifecycle.coordinator",
                  PLUGIN / "lifecycle" / "coordinator.py")
events_mod = _load("sap.events", PLUGIN / "events.py")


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
        if "state" in payload:
            self.sub.state = payload["state"]
        return self.sub


def make_sub(state="R"):
    return types.SimpleNamespace(id=1, name="测试剧", season=1, state=state)


class TransferPending105Test(unittest.TestCase):
    def setUp(self):
        self.sub = make_sub()
        self.oper = FakeOper(self.sub)
        self.store = {}

        def read(key):
            return self.store.get(key) or {}

        def update(key, updater):
            data = updater(self.store.get(key) or {})
            self.store[key] = data
            return data

        self.read, self.update = read, update
        self.coordinator_state = state_mod.PendingStateCoordinator(
            read, update, subscribe_oper=self.oper)
        self.lifecycle = coord_mod.SubscribeLifecycleCoordinator(
            config=types.SimpleNamespace(pending_enhanced_enabled=True),
            subscribe_oper=self.oper, pause_manager=None,
            pending_judge=None, pending_state=self.coordinator_state)

    def sources(self):
        return (self.store.get("subscribes", {}).get("1", {})
                .get("pending_sources") or {})

    def test_mark_transfer_pending_enters_p_with_meta(self):
        result = self.lifecycle.mark_transfer_pending(
            self.sub, reason="转存待入库",
            meta={"episodes": [3, 4], "submitted_at": 1000.0, "via": "补全"})
        self.assertEqual(result.state, "P")
        self.assertEqual(self.sub.state, "P")
        entry = self.sources()["transfer_pending"]
        self.assertEqual(entry["reason"], "转存待入库")
        self.assertEqual(entry["episodes"], [3, 4])
        self.assertEqual(entry["submitted_at"], 1000.0)

    def test_multi_source_not_released_early(self):
        # download_pending + transfer_pending 并存：解除转存不误释放下载。
        self.coordinator_state.mark_active(
            self.sub, source="download_pending", reason="下载中")
        self.lifecycle.mark_transfer_pending(self.sub, reason="转存待入库")
        self.lifecycle.clear_transfer_pending(1, reason="整理成功")
        self.assertEqual(self.sub.state, "P")
        self.assertIn("download_pending", self.sources())
        self.assertNotIn("transfer_pending", self.sources())
        # 最后一个来源解除才恢复 R。
        self.coordinator_state.clear_active(
            self.sub, source="download_pending", reason="下载整理完成")
        self.assertEqual(self.sub.state, "R")

    def test_guard_veto_survives_transfer_clear(self):
        self.coordinator_state.mark_active(
            self.sub, source="guard_veto", reason="完成前观察")
        self.lifecycle.mark_transfer_pending(self.sub, reason="转存待入库")
        self.lifecycle.clear_transfer_pending(1, reason="超时")
        self.assertEqual(self.sub.state, "P")
        self.assertIn("guard_veto", self.sources())

    def test_orphan_reconcile_keeps_registered_transfer(self):
        self.lifecycle.mark_transfer_pending(self.sub, reason="转存待入库")
        changed = self.coordinator_state.reconcile_orphaned(
            self.sub, reason="一致性检查")
        self.assertFalse(changed)
        self.assertEqual(self.sub.state, "P")

    def test_paused_not_overridden(self):
        self.sub.state = "S"
        result = self.lifecycle.mark_transfer_pending(
            self.sub, reason="转存待入库")
        self.assertEqual(result.state, "S")
        self.assertEqual(self.sub.state, "S")
        self.assertEqual(self.sources(), {})

    def test_event_routing_mark_and_clear(self):
        proxy = events_mod.EventProxy(
            subscribe_oper=self.oper, lifecycle=self.lifecycle)
        proxy.on_plugin_action(types.SimpleNamespace(event_data={
            "action": "transfer_pending_mark", "subscribe_id": 1,
            "episodes": [5], "submitted_at": 2000.0, "via": "监控",
            "reason": "转存待入库"}))
        self.assertEqual(self.sub.state, "P")
        self.assertEqual(self.sources()["transfer_pending"]["episodes"], [5])
        proxy.on_plugin_action(types.SimpleNamespace(event_data={
            "action": "transfer_pending_clear", "subscribe_id": 1,
            "reason": "整理成功"}))
        self.assertEqual(self.sub.state, "R")
        self.assertEqual(self.sources(), {})


if __name__ == "__main__":
    unittest.main()
