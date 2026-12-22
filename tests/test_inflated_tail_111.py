# -*- coding: utf-8 -*-
"""v1.1.1 TMDB 集数膨胀假缺集回归。

案例来源：《现在就出发》S04 正片 finale E20 已齐，TMDB 季集数 51
（E21-E51 加更/纯享/花絮全无播出日期，仅 E01/E17 有日期，
E20/E46 双 finale），订阅 total=51 lack=31 永不完结且被
pre_air「开播日期未知」暂停。
"""
import enum
import importlib.util
import logging
import pathlib
import sys
import types
import unittest
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins.v3" / "subscribeassistantplus"
TODAY = date(2026, 12, 22)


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


class MediaType(enum.Enum):
    MOVIE = "电影"
    TV = "电视剧"
    UNKNOWN = "未知"


class MediaSource(enum.Enum):
    TMDB = "themoviedb"
    Douban = "douban"


def _install_stubs():
    logger = logging.getLogger("sap-111-test")
    _mod("app")
    _mod("app.sdk")
    _mod("app.sdk.logging", logger=logger)
    _mod("app.sdk.media", MetaInfo=object)
    _mod("app.schemas")
    _mod("app.schemas.event", SubscribeEpisodesRefreshEventData=object)
    _mod("app.schemas.types", MediaType=MediaType, MediaSource=MediaSource)
    _mod("sap111")
    _mod("sap111.shared")
    _mod("sap111.shared.log", detail=lambda *a, **kw: None)
    _mod("sap111.shared.update",
         update_subscribe=lambda oper, sid, payload: oper.update(sid, payload))
    _mod("sap111.engine")
    _mod("sap111.pause")
    _mod("sap111.lifecycle")


_install_stubs()
subscribe_mod = _load("sap111.shared.subscribe", PLUGIN / "shared" / "subscribe.py")
media_mod = _load("sap111.shared.media", PLUGIN / "shared" / "media.py")
types_mod = _load("sap111.engine.types", PLUGIN / "engine" / "types.py")
signals_mod = _load("sap111.engine.signals", PLUGIN / "engine" / "signals.py")
scope_mod = _load("sap111.engine.scope", PLUGIN / "engine" / "scope.py")
airing_mod = _load("sap111.pause.airing", PLUGIN / "pause" / "airing.py")
sync_mod = _load("sap111.lifecycle.total_episode_sync",
                 PLUGIN / "lifecycle" / "total_episode_sync.py")


def make_sub(**kw):
    base = dict(
        id=770, name="现在就出发", type="电视剧", season=4, state="S",
        total_episode=51, lack_episode=31, start_episode=0,
        media_source="themoviedb", media_id="231620", episode_group=None,
        best_version=1, best_version_full=0, manual_total_episode=0,
        note=list(range(1, 21)), episode_priority={}, year="2023",
        last_update="2026-12-19 06:23:40", username="",
    )
    base.update(kw)
    return types.SimpleNamespace(**base)


def ep(number, air=None, kind="standard", season=4):
    return {"episode_number": number, "air_date": air,
            "episode_type": kind, "season_number": season}


def eps_770():
    rows = []
    for n in range(1, 52):
        air = None
        if n == 1:
            air = "2026-10-10"
        elif n == 17:
            air = "2026-12-05"
        kind = "finale" if n in (20, 46) else "standard"
        rows.append(ep(n, air, kind))
    return rows


class InflatedTailCapTest(unittest.TestCase):
    def test_770_case_caps_at_finale_20(self):
        cap = media_mod.inflated_tail_cap(make_sub(), eps_770(), as_of=TODAY)
        self.assertIsNotNone(cap)
        self.assertEqual(cap["cap"], 20)
        self.assertEqual(cap["tail_count"], 31)
        self.assertEqual(cap["last_dated_episode"], 17)

    def test_cap_still_hits_after_total_already_capped(self):
        sub = make_sub(total_episode=20, lack_episode=0, manual_total_episode=1)
        cap = media_mod.inflated_tail_cap(sub, eps_770(), as_of=TODAY)
        self.assertIsNotNone(cap)
        self.assertEqual(cap["cap"], 20)

    def test_real_ongoing_with_future_dated_tail_not_capped(self):
        rows = [ep(n, "2026-12-01") for n in range(1, 21)]
        rows[19] = ep(20, "2026-12-01", "finale")
        rows += [ep(n, "2027-01-05") for n in range(21, 27)]
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(total_episode=26), rows, as_of=TODAY))

    def test_undated_tail_without_finale_not_capped(self):
        # 完美世界/家在澳门形态：无 finale、尾集无日期但有未来排期
        rows = [ep(n, "2027-01-28") for n in range(1, 30)]
        rows += [ep(n, None) for n in range(30, 40)]
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(total_episode=39), rows, as_of=TODAY))

    def test_middle_missing_episode_not_capped(self):
        sub = make_sub(note=[n for n in range(1, 21) if n != 10])
        self.assertIsNone(
            media_mod.inflated_tail_cap(sub, eps_770(), as_of=TODAY))

    def test_within_cooldown_not_capped(self):
        rows = eps_770()
        rows[16] = ep(17, "2026-12-20")
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))

    def test_short_tail_not_capped(self):
        rows = [ep(n, "2026-10-10") for n in range(1, 21)]
        rows[19] = ep(20, None, "finale")
        rows += [ep(21, None), ep(22, None)]
        sub = make_sub(total_episode=22)
        self.assertIsNone(media_mod.inflated_tail_cap(sub, rows, as_of=TODAY))

    def test_one_dated_tail_episode_not_capped(self):
        rows = eps_770()
        rows[30] = ep(31, "2026-12-01")
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))

    def test_no_dated_episode_at_all_not_capped(self):
        rows = [ep(n, None, "finale" if n == 20 else "standard")
                for n in range(1, 52)]
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))


class SignalsCapTest(unittest.TestCase):
    def _scope(self, sub, rows):
        mediainfo = types.SimpleNamespace(tmdb_info={"status": "Returning Series"})
        return scope_mod.build_scope(sub, mediainfo, lambda *a, **k: rows)

    def test_capped_scope_completion_signal(self):
        scope = self._scope(make_sub(), eps_770())
        self.assertEqual(scope.inflated_cap, 20)
        self.assertEqual(scope.total, 20)
        self.assertFalse(scope.high_risk)
        self.assertFalse(signals_mod.has_scope_future_episode(scope, as_of=TODAY))
        self.assertTrue(signals_mod.all_scope_episodes_aired(scope, as_of=TODAY))
        mediainfo = types.SimpleNamespace(tmdb_info={"status": "Returning Series"})
        signal = signals_mod.check_e_signal(mediainfo, scope, as_of=TODAY)
        self.assertIsNotNone(signal)
        self.assertTrue(signal.completed)
        self.assertEqual(signal.signals, ["E:finale_inflated_tail"])

    def test_ongoing_scope_still_blocked_by_future(self):
        rows = [ep(n, "2026-12-01") for n in range(1, 21)]
        rows += [ep(n, "2027-01-05") for n in range(21, 27)]
        sub = make_sub(total_episode=26, lack_episode=6)
        scope = self._scope(sub, rows)
        self.assertEqual(scope.inflated_cap, 0)
        self.assertTrue(signals_mod.has_scope_future_episode(scope, as_of=TODAY))


class PreAirTest(unittest.TestCase):
    def _checker(self):
        return airing_mod.AiringPauseChecker(
            pause_days=10, evidence_pipeline=None,
            movie_air_days=2, tv_air_days=2, pause_delay_days=3)

    def test_downloaded_tv_not_paused_for_unknown_air_date(self):
        mediainfo = types.SimpleNamespace(
            season_info=[], media_source=MediaSource.TMDB, release_date=None)
        self.assertIsNone(self._checker().check_pre_air(
            make_sub(), mediainfo, as_of=TODAY, episodes=[]))

    def test_undownloaded_tv_unknown_air_date_still_paused(self):
        mediainfo = types.SimpleNamespace(
            season_info=[], media_source=MediaSource.TMDB, release_date=None)
        sub = make_sub(note=[], episode_priority={}, total_episode=20,
                       lack_episode=20, state="R")
        record = self._checker().check_pre_air(
            sub, mediainfo, as_of=TODAY, episodes=[])
        self.assertIsNotNone(record)
        self.assertEqual(record.reason, "pre_air")


class FakeOper:
    def __init__(self, sub):
        self.sub = sub
        self.updates = []

    def list(self, **kw):
        return [self.sub]

    def get(self, sid):
        return self.sub if sid == self.sub.id else None

    def update(self, sid, payload):
        self.updates.append((sid, dict(payload)))
        for k, v in payload.items():
            setattr(self.sub, k, v)
        return self.sub


def make_sync(sub, tmdb_total, rows):
    oper = FakeOper(sub)
    sync = sync_mod.TotalEpisodeSync(
        subscribe_oper=oper,
        tmdb_info_fn=lambda tmdb_id: {"seasons": [
            {"season_number": sub.season, "episode_count": tmdb_total}]},
        tmdb_episodes_fn=lambda *a, **k: rows,
        cooldown_days=14,
    )
    return sync, oper


class TotalEpisodeSyncCapTest(unittest.TestCase):
    def test_inflated_total_shrinks_to_cap_and_locks_manual(self):
        sub = make_sub()
        sync, oper = make_sync(sub, 51, eps_770())
        # 模拟 2026-12-22 之后运行：封顶冷却期以真实今天判定，
        # 最后有日期集 2026-12-05，真实运行日须晚于 2026-12-19。
        result = sync.run_once()
        self.assertEqual(sub.total_episode, 20)
        self.assertEqual(sub.lack_episode, 0)
        self.assertEqual(sub.manual_total_episode, 1)
        self.assertEqual(result["capped"], 1)

    def test_cap_prevents_expansion_from_finale_total(self):
        sub = make_sub(total_episode=20, lack_episode=0)
        sync, oper = make_sync(sub, 51, eps_770())
        result = sync.run_once()
        self.assertEqual(sub.total_episode, 20)
        self.assertEqual(sub.manual_total_episode, 1)
        self.assertEqual(result["capped"], 1)

    def test_real_ongoing_still_expands(self):
        rows = [ep(n, "2027-01-11", season=1) for n in range(1, 27)]
        sub = make_sub(id=531, name="一斩苍穹", season=1, total_episode=20,
                       lack_episode=3, note=list(range(1, 18)), state="R")
        sync, oper = make_sync(sub, 26, rows)
        sync.run_once()
        self.assertEqual(sub.total_episode, 26)
        self.assertEqual(sub.manual_total_episode, 0)

    def test_no_shrink_without_cap(self):
        rows = [ep(n, "2026-12-01", season=1) for n in range(1, 11)]
        sub = make_sub(id=999, season=1, total_episode=20, lack_episode=5,
                       note=list(range(1, 16)), state="R")
        sync, oper = make_sync(sub, 10, rows)
        sync.run_once()
        self.assertEqual(sub.total_episode, 20)


def eps_770_real():
    # 真实 TMDB 形态（2026-12-22 复核）：E01-E20 全有日期
    # （E20=2026-12-13、standard 非 finale），E21-E51 全无日期，
    # 唯一 finale 在无日期的 E46。
    rows = []
    for n in range(1, 52):
        air = None
        if n <= 20:
            air = "2026-12-13" if n == 20 else "2026-11-01"
        kind = "finale" if n == 46 else "standard"
        rows.append(ep(n, air, kind))
    return rows


class DatedPrefixCapTest(unittest.TestCase):
    def test_real_shape_caps_at_last_dated_20(self):
        cap = media_mod.inflated_tail_cap(make_sub(), eps_770_real(), as_of=TODAY)
        self.assertIsNotNone(cap)
        self.assertEqual(cap["cap"], 20)
        self.assertEqual(cap["cap_kind"], "dated_prefix")
        self.assertEqual(cap["tail_count"], 31)

    def test_real_shape_within_7d_cooldown_not_capped(self):
        rows = eps_770_real()
        rows[19] = ep(20, "2026-12-20")
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))

    def test_dated_prefix_future_tail_not_capped(self):
        rows = eps_770_real()
        rows[25] = ep(26, "2027-01-10")
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))

    def test_dated_prefix_gap_in_prefix_not_capped(self):
        rows = eps_770_real()
        rows[9] = ep(10, None)
        # 前缀断在 E09，E10-E20 有日期在尾集内 -> 不封顶
        self.assertIsNone(
            media_mod.inflated_tail_cap(make_sub(), rows, as_of=TODAY))


class ManualLockSyncTest(unittest.TestCase):
    def test_manual_complete_not_expanded_by_inflated_total(self):
        sub = make_sub(total_episode=20, lack_episode=0,
                       manual_total_episode=1, state="R",
                       episode_priority={str(n): 96 for n in range(1, 21)})
        sync, oper = make_sync(sub, 51, eps_770_real())
        result = sync.run_once()
        self.assertEqual(sub.total_episode, 20)
        self.assertEqual(sub.lack_episode, 0)
        self.assertEqual(oper.updates, [])
        self.assertEqual(result["capped"], 1)

    def test_manual_ongoing_still_expands(self):
        # 在追 manual 剧（吞噬星空形态）：lack>0 照常扩集
        rows = [ep(n, "2026-12-01", season=1) for n in range(1, 301)]
        sub = make_sub(id=429, name="吞噬星空", season=1, total_episode=300,
                       lack_episode=45, manual_total_episode=1, state="R",
                       note=list(range(1, 256)))
        sync, oper = make_sync(sub, 310, rows)
        sync.run_once()
        self.assertEqual(sub.total_episode, 310)

    def test_manual_complete_unlocks_when_tail_gets_date(self):
        rows = eps_770_real()
        rows[20] = ep(21, "2027-01-05")
        sub = make_sub(total_episode=20, lack_episode=0,
                       manual_total_episode=1, state="R")
        sync, oper = make_sync(sub, 51, rows)
        sync.run_once()
        self.assertEqual(sub.total_episode, 51)


if __name__ == "__main__":
    unittest.main()
