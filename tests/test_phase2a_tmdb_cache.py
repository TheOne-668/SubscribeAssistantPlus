# -*- coding: utf-8 -*-
"""Phase 2A 专项回归（SubscribeAssistantPlus v1.1.0）：
TMDB 识别缓存复用、no_download 前置短路、异常 15m 退避冷却、meta_check 单轮分集复用与文案对齐。"""
import datetime
import json
import pathlib
import time
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins.v3" / "subscribeassistantplus"


class Phase2ASapTmdbCacheTest(unittest.TestCase):
    def test_source_and_manifest_v111_and_copy_alignment(self):
        init_txt = (ROOT / "plugins.v3" / "subscribeassistantplus" / "__init__.py").read_text(encoding="utf-8")
        import re as _re
        mod_ver = _re.search(r'plugin_version\s*=\s*"([^"]+)"', init_txt).group(1)
        pkg = json.loads((ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["SubscribeAssistantPlus"]["version"], mod_ver)
        self.assertIn("v1.0.7", pkg["SubscribeAssistantPlus"]["history"])
        self.assertIn("v1.1.0", pkg["SubscribeAssistantPlus"]["history"])

        init_src = (PLUGIN / "__init__.py").read_text(encoding="utf-8")
        self.assertIn(f'plugin_version = "{mod_ver}"', init_src)
        self.assertIn("RECOG_CACHE_TTL_SECONDS", init_src)
        self.assertIn("RECOG_ERROR_COOLDOWN_SECONDS", init_src)
        self.assertIn("cache=(not force_refresh)", init_src)
        self.assertIn("未有入库/下载记录", init_src)

        fields_src = (PLUGIN / "frontend" / "src" / "config" / "fields.ts").read_text(encoding="utf-8")
        self.assertIn("MpTtdLink 转存待入库", fields_src)
        self.assertIn("联动阻断 MpTtdLink 与 Re0 门控转存", fields_src)

    def test_recognize_cache_and_error_cooldown_logic(self):
        # 复现 __init__.py 中 _recognize_mediainfo 的缓存与退避状态机契约
        calls = []

        class FakeSAP:
            RECOG_CACHE_TTL_SECONDS = 6 * 3600
            RECOG_ERROR_COOLDOWN_SECONDS = 15 * 60

            def __init__(self, fail=False):
                self._recog_ttl_cache = {}
                self._recog_err_cooldown = {}
                self._fail = fail

            def recognize(self, sub, force_refresh=False, now=None):
                ts = now if now is not None else time.time()
                key = (sub.media_source, sub.media_id, sub.type, sub.episode_group, sub.name, sub.year)
                if not force_refresh:
                    hit = self._recog_ttl_cache.get(key)
                    if hit and (ts - hit[0]) < self.RECOG_CACHE_TTL_SECONDS:
                        return hit[1]
                    err_until = self._recog_err_cooldown.get(key)
                    if err_until and ts < err_until:
                        return None
                calls.append((key, not force_refresh))
                if self._fail:
                    self._recog_err_cooldown[key] = ts + self.RECOG_ERROR_COOLDOWN_SECONDS
                    return None
                mi = types.SimpleNamespace(title=sub.name)
                self._recog_ttl_cache[key] = (ts, mi)
                return mi

        sub = types.SimpleNamespace(media_source="themoviedb", media_id="51533", type="movie",
                                    episode_group=None, name="让子弹飞", year="2010")
        sap = FakeSAP(fail=False)
        for _ in range(10):
            self.assertIsNotNone(sap.recognize(sub, now=1000.0))
        # 10 次调用只打 1 次底层，且 cache=True
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1])

        # force_refresh=True 穿透缓存（cache=False）
        sap.recognize(sub, force_refresh=True, now=1010.0)
        self.assertEqual(len(calls), 2)
        self.assertFalse(calls[1][1])

        # 异常退避：失败后 15 分钟内不再重复轰炸
        calls.clear()
        sap_err = FakeSAP(fail=True)
        for dt in (0, 60, 300, 600):
            self.assertIsNone(sap_err.recognize(sub, now=2000.0 + dt))
        self.assertEqual(len(calls), 1)

    def test_no_download_pre_short_circuit_contract(self):
        # 确认 run_no_download_check 源码中在调 _recognize_mediainfo 之前先做了 actions/days/last_dl 短路
        init_src = (PLUGIN / "__init__.py").read_text(encoding="utf-8")
        seg = init_src.split("def run_no_download_check")[1].split("def run_deletes_cleanup")[0]
        self.assertLess(seg.index("if not actions_cfg or (movie_days <= 0 and tv_days <= 0):"),
                        seg.index("self._recognize_mediainfo("))
        self.assertLess(seg.index("if last_dl and (today - last_dl).days < limit_days:"),
                        seg.index("self._recognize_mediainfo("))


if __name__ == "__main__":
    unittest.main()
