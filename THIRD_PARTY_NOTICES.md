# SynapBox 开源组件声明

## 主机端原创代码

本工单新增的 FastAPI 后端、React 控制台与启动脚本采用双重许可，使用者可任选 Apache-2.0 或 MIT（SPDX 表达式 `Apache-2.0 OR MIT`）。音频文件的使用权由素材本身的授权决定。[Apache-2.0 正文](https://www.apache.org/licenses/LICENSE-2.0.txt) · [MIT 正文](https://opensource.org/license/mit)

Copyright (c) 2026 SynapBox contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the “Software”), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

浏览器运行时使用 React、React DOM（MIT）和 Lucide 图标（ISC，部分 Feather 图标为 MIT）。静态构建携带运行时及点阵字体的许可原文。[浏览器分发声明](frontend/public/NOTICE.txt)

## 网易云流媒体与扫码

主机端使用 greats3an 的 PyNCM 1.8.1 访问网易云音乐。发布包附带 Apache License 2.0 原文，依赖锁定到该版本的 PyPI wheel。歌曲播放权限由网易云和当前会话决定。[PyNCM 1.8.1 发布包](https://files.pythonhosted.org/packages/58/f4/05d7a0116bd70dcef0f7214c0e9ee6a50a124525eaefc5c2bb0c5085f0b7/pyncm-1.8.1-py3-none-any.whl) · [Apache-2.0 许可证](https://www.apache.org/licenses/LICENSE-2.0)

扫码图由 python-qrcode 在本机生成。该库采用 BSD-3-Clause，版权归 Lincoln Loop 及其贡献者。包内同时保留 Kazuhiko Arase 的 QR 编码实现及其 MIT 声明。[python-qrcode 8.2 许可证](https://github.com/lincolnloop/python-qrcode/blob/v8.2/LICENSE)

## 独立下位机及串口边界

`firmware_esp32/` 是在 ESP32-S3 的 MicroPython 解释器中独立运行的程序。主机通过 USB 串口交换按换行符分隔的 JSON 遥测和显示帧。Python 主机映像与浏览器构建只包含主机端依赖。网页的像素眼睛由 Canvas 独立绘制。包含 RoboEyes 的下位机组合按 GPL-3.0 分发，下位机对应源码、适配层与许可证随工程提供。分发该组合时应一并提供对应源码和保留声明。

| 下位机组件 | 工程内源码与许可 | 固定上游版本 |
| --- | --- | --- |
| rdagger/micropython-ssd1309 | `vendor/ssd1309.py`，MIT；[许可证](firmware_esp32/vendor/licenses/ssd1309-MIT.txt) | [9a956c3](https://github.com/rdagger/micropython-ssd1309/tree/9a956c363a8fd95aacbd406f8e40e18d7edd90ab) |
| AntonVanke/MicroPython-uFont | `vendor/ufont.py`，MIT；[许可证](firmware_esp32/vendor/licenses/ufont-MIT.txt) | [ccf2cc1](https://github.com/AntonVanke/MicroPython-uFont/tree/ccf2cc13e49de3d5603d582c4cf3844be8bd2dfe) |
| mchobby/micropython-roboeyes | `vendor/roboeyes.py`，GPL-3.0。原版 Dennis Hoelscher，MicroPython 移植 Dominique Meurisse。[许可证](firmware_esp32/vendor/licenses/roboeyes-GPL-3.0.txt) | [f3e609f](https://github.com/mchobby/micropython-roboeyes/tree/f3e609f8a1f5dcb8d2b4c86860246edf795edb39) |
| mchobby/esp8266-upy 的 FBGFX | RoboEyes 实际导入 `fbutil.FBUtil`。随附原始 `fbutil.py` 与源码中的来源说明。该版本 FBGFX 目录未单列 LICENSE，其引用的 Adafruit MicroPython GFX 许可随附于此。[Adafruit MIT 原文](firmware_esp32/vendor/licenses/Adafruit-GFX-LICENSE.txt) | [503a350 / FBGFX](https://github.com/mchobby/esp8266-upy/tree/503a3502515821e9531d8ae05dbe752b339c22a1/FBGFX) |
| GNU Unifont 14 字形 | 采用 uFont 上述提交随附的 `unifont-14-12917-16.v3.bmf`，按 SIL OFL 1.1 使用。GNU Unifont 同时提供 GPL-2.0-or-later 加字体嵌入例外。[随附许可](firmware_esp32/vendor/licenses/Unifont-LICENSE.txt) | [GNU Unifont](https://unifoundry.com/unifont/) |

FBGFX 源码另列出 Adafruit C++ 图形代码与 framebuf2，本工程随附其 BSD 和 MIT 授权声明。网页构建复用 OFL 点阵字库以逐像素绘制中文曲名。以上四个 MicroPython 源模块按固定提交原样内置。Python 与 npm 安装的第三方依赖保留各自包内的许可证。[Adafruit BSD 原文](firmware_esp32/vendor/licenses/Adafruit-GFX-BSD.txt) · [framebuf2 MIT 原文](firmware_esp32/vendor/licenses/framebuf2-MIT.txt)
