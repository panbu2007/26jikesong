# 本地曲库

将已获授权的 MP3、WAV、FLAC 或 OGG 文件放进对应声场目录。文件名即曲名，推荐用「歌手 - 歌名.mp3」。支持中文、空格、子目录及大小写扩展名。

启动时自动扫描。运行中增删素材后点击播放器的「刷新曲库」，或向 `/api/library/rescan` 发送 POST。浏览器从 `/audio/<目录>/<文件名>` 播放，另一个控制台也能收到更新。

| 目录 | 声场 |
| --- | --- |
| `piano_calm/` | 轻柔钢琴 |
| `epic_battle/` | 高燃电子 |
| `lofi_beats/` | Lo-Fi 节拍 |
| `acoustic_jazz/` | 原声爵士 |
| `gem_pop_rock/` | 流行摇滚 |
| `gem_acoustic/` | 不插电弹唱 |
| `upbeat_pop/` | 轻快流行 |
| `ambient/` | 独立的环境音轨。雨声用 `rain.mp3`，柴火声用 `campfire.mp3`，也可使用其他支持的扩展名。 |

`manifest.json` 保存初始标签、七组程序化音色与环境音层参数。空曲库下，点击「合成试听」即可听到选定声场，雨声开关可叠加程序化雨声。
