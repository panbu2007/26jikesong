# 本地曲库

将已获授权的 MP3、WAV、FLAC 或 OGG 文件放进对应声场目录。文件名即曲名，推荐用「歌手 - 歌名.mp3」。支持中文、空格、子目录及大小写扩展名。

启动时自动扫描。运行中增删素材后点击播放器的「刷新曲库」，或向 `/api/library/rescan` 发送 POST。浏览器从 `/audio/<目录>/<文件名>` 播放，另一个控制台也能收到更新。

| 目录 | 声场 |
| --- | --- |
| `piano_calm/` | 古典 · 钢琴 |
| `acoustic_jazz/` | 爵士 · 器乐 |
| `lofi_beats/` | Lo-Fi · 轻节拍 |
| `folk_acoustic/` | 民谣 · 原声 |
| `rnb_soul/` | R&B · 律动 |
| `upbeat_pop/` | 流行 |
| `hiphop_rap/` | 说唱 · Hip-Hop |
| `rock_band/` | 摇滚 |
| `epic_battle/` | 电子 |
| `ambient/` | 自然环境音。雨声用 `rain.mp3`，柴火声用 `campfire.mp3`，也可使用其他支持的扩展名。 |

`manifest.json` 定义九种音乐流派的顺序、名称、能量、人声标签和合成音色，以及雨声、柴火两种独立环境音。空曲库下也可点击「合成试听」听到选定流派，并在主轨上叠加环境音。
