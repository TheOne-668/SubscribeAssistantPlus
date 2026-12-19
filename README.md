# 🖤 SubscribeAssistantPlus · 订阅助手（自用版）

![Version](https://img.shields.io/badge/version-1.0.5-d4af37) ![MoviePilot](https://img.shields.io/badge/MoviePilot-%3E%3D3.2.14-1c1c1e) ![License](https://img.shields.io/badge/license-GPL--3.0-1c1c1e)

> 多场景管理 MoviePilot 订阅，实现订阅全生命周期管理。

## 🙏 来源

本插件 fork 自 [InfinityPacer/MoviePilot-Plugins](https://github.com/InfinityPacer/MoviePilot-Plugins) 的 SubscribeAssistantEnhanced（订阅助手（增强版））v0.7.15，遵循 GPL-3.0，改动清单见 [FORK.md](FORK.md)。

## ✨ 自用版改动

- 🎬 **未入库电影不计时**：电影洗版时限从首次下载/入库起算，未入库不倒计时
- ⏸️ **分集时限优化**：待定（P）态仅 guard_veto（完成前观察）跳过结案，其他待定原因到期照常结案
- 🔢 **TMDB 季集数同步**：定期同步季集数（只扩不缩），周期可配置（默认 6 小时）
- 🛡️ **电影洗版完成守卫**（v1.0.3）：洗版时限未满时否决 MP 按 `current_priority==100` 直接判完成，保留订阅继续洗版
- ⏱️ **电影洗版时限分档**（v1.0.4）：已判定洗版完成（顶档）与未判定完成分开计时，见下方口径
- 📥 **转存待入库待定**（v1.0.5）：新增 `transfer_pending` 待定来源，与下载待定、完结守卫、待定判定多来源仲裁，任一来源未解除保持待定（P）
- 🏷️ 改名隔离：类名/配置前缀独立，可与原版并存

## 🔗 与 MpTtdLink 三件套配合

本插件是 MP + TTD 联动三件套的一环，建议与以下两个组件配合使用：

| 组件 | 位置 | 职责 |
| --- | --- | --- |
| MpTtdLink | MoviePilot 插件 | 选片、转存提交、入库确认与整合通知 |
| MP-TTD 联动工具箱 | TgtoDrive（TTD）侧 | 网盘整理、STRM 生成与状态回传 |
| SubscribeAssistantPlus（本插件） | MoviePilot 插件 | 订阅生命周期、洗版时限与待定仲裁 |

配合点：MpTtdLink 提交 TTD 转存成功后，经 PluginAction 事件向本插件登记 `transfer_pending`（转存待入库）待定；整理成功、失败终局或超时后解除。期间订阅保持待定（P），不会被误判完成或误释放；其他待定来源（下载待定、完结守卫、待定判定）未解除时，解除转存待定也不会误释放订阅。未安装 MpTtdLink 时该来源不会被登记，本插件其余功能不受影响。

## ⏱️ 洗版时限口径

自用推荐配置（配置页可调，0 = 不限）：

- 🎬 **电影**：已判定洗版完成（顶档，`current_priority>=100`）**3 天**（`best_version_movie_top_remaining_days`，默认 3）；未判定完成 **7 天**（`best_version_movie_remaining_days`，需自行设为 7）
- 📺 **剧集**：全集洗版 **3 天**（`best_version_tv_remaining_days`，需自行设为 3）；分集洗版 **7 天**（`best_version_episode_remaining_days`，需自行设为 7）

电影完成守卫与洗版巡检共用同一分档口径：时限未满否决完成且不进待定，时限到期由洗版巡检标记后放行；时限为 0（不限）不拦截。

## 📦 安装

MoviePilot 插件市场添加本仓库后安装「订阅助手（自用版）」。注意配置与原版隔离，切换需重新配置。

## 📄 许可证

GPL-3.0，见 [LICENSE](LICENSE)。
