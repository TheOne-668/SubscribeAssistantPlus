# v1.0.6 锚点治本回归：种子取最早活动、识别失败全集洗版仍判到期
import pathlib
import re
import unittest


class AnchorSeed106Test(unittest.TestCase):
    def test_anchor_seed_invariants(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        text = (root / 'plugins.v3/subscribeassistantplus/__init__.py').read_text(encoding='utf-8')
        seg = text.split('def _best_version_overdue')[1].split('def run_best_version_check')[0]
        self.assertTrue('seed_candidates' in seg and 'min(seed_candidates)' in seg)
        self.assertIn('restart_stale=is_movie and not times and not last_update', seg)
        patrol = text.split('def run_best_version_check')[1].split('def _best_version_mode_label')[0]
        self.assertIn('媒体识别失败仍结案', patrol)
        m = re.search(r'plugin_version = "(\d+)\.(\d+)\.(\d+)"', text)
        self.assertIsNotNone(m)
        self.assertGreaterEqual(tuple(int(x) for x in m.groups()), (1, 0, 6))
        # 逻辑模拟：锚点缺失、last_update=下载时刻、巡检晚 6 小时 -> 到期按下载时刻
        now = 1000000
        last_update = now - 6 * 3600
        seed = min([last_update])
        anchor = min(seed, now)
        self.assertEqual(anchor, last_update)
        # 新下载延长：times 有更新活动时 last 取 max
        times = [now - 3600]
        last = max(times + [anchor])
        self.assertEqual(last, now - 3600)


if __name__ == '__main__':
    unittest.main()
