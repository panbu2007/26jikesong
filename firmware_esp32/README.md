# ESP32-S3 点亮与串口联调

## 独立自检

1. 给 ESP32-S3-N16R8 准备 MicroPython 的 `ESP32_GENERIC_S3-SPIRAM_OCT` 固件。在 Thonny 中选择「MicroPython (ESP32)」与对应的 COM 口。[MicroPython 官方下载页](https://micropython.org/download/ESP32_GENERIC_S3/)
2. 断电接线，以下均为 GPIO 编号。OLED 接 3.3 V 并共地。HC-SR04 使用 5 V 供电，ECHO 经分压或电平转换降至 ESP32 的 3.3 V 输入范围后再接 GPIO 5。[HC-SR04 接线参考](https://learn.adafruit.com/distance-measurement-ultrasound-hcsr04/connect-the-sensor)
3. 在 Thonny 的文件面板把本目录的 `pin_config.py`、`sensors.py`、`oled_composer.py`、`hw_selftest.py` 上传到**设备根目录**。把整个 `vendor/` 文件夹上传成设备上的 `/vendor/`，其中包含字体文件。自检可独立于电脑端服务运行。
4. 打开设备上的 `/hw_selftest.py`，按 **F5**。每 2.2 秒切换一次，循环依次展示 DEFAULT、HAPPY、CURIOUS、左眼 wink、困惑摇头、雨滴叠加六段频谱及中文曲名。每 0.5 秒 Shell 输出距离、原始 ADC、归一化照度、旋钮计数、音量、按键与触摸电平。400 ms 内双击可看到 `TOUCH_TAP double_tap`。按 **Ctrl+C** 结束。

| 外设 | 接线 |
| --- | --- |
| SSD1309 七针 SPI | GND→GND，VCC→3V3，D0/SCK→12，D1/MOSI→11，RES→8，DC→9，CS→10 |
| HC-SR04 | TRIG→4，ECHO→分压→5。无回波或超量程显示 400 cm。小于 65 cm 判定入座 |
| 光敏模块 | AO→6，3.3 V 供电。原始 ADC 映射至 0–1000，低于 220 判定暗光 |
| 旋转编码器 | CLK→15，DT→16，SW→17（低电平按下） |
| 金属触摸 | SIG→18（高电平触摸） |

默认总线由 `pin_config.py` 的 `OLED_DRIVER_MODE` 指定，自检启动时会打印实际引脚。四针备用板可设为 `I2C_4PIN`，SCL→9、SDA→8、地址 0x3C，同时更新主机根目录 `.env` 对应显示标识。

## 主机联调

自检后将 `main.py` 上传为设备根目录的 `/main.py`。退出 Thonny 释放串口，复位开发板，再在电脑运行根目录的 `start_dev.ps1`。主机只有收到符合协议的遥测包后才显示串口在线。AUTO 枚举常用 ESP32 USB/串口桥，其他 USB 转串口芯片可在 `.env` 中指定 `ESP32_SERIAL_PORT=COMx`。

主循环用同一个 USB REPL 串口，115200 波特，按 LF 分帧。板端约 10 Hz 采样环境，每 500 ms 发送一次完整心跳。环境状态变化和交互事件即时发送。主机约 12 Hz 下发 OLED 状态，单次动画按事件触发。中文曲名用 uFont 的 BMFont 从 `/vendor/unifont-14-12917-16.v3.bmf` 按需读字，渲染后缓存像素并滚动显示。

在网页注入 `SYNAPSE_WINK` 或 `AMBIENT_RAIN` 可检查下行。在板上旋动编码器或双击可检查上行。返回 Thonny 自检前，请先在启动服务的 PowerShell 按 Ctrl+C 释放串口。

## 塔菲表情

128×64 单色逐帧表情。塔菲的画面保留头发、刘海、侧发和五官，红字标题已去掉。好、敬礼、嘘是手势，不是塔菲。

| 名字 | 输入 |
| --- | --- |
| 平静 | `idle` / `平静` |
| 笑 | `smile` / `笑` |
| 生气 | `angry` / `生气` |
| 哭 | `cry` / `哭` |
| 委屈 | `pout` / `委屈` |
| 惊讶 | `surprise` / `惊讶` |
| 喜欢 | `love` / `喜欢` |
| 晕 | `dizzy` / `晕` |
| 眨眼 | `wink` / `眨眼` |
| 害羞 | `shy` / `害羞` |
| 好 | `ok` / `好` / `好的` |
| 敬礼 | `salute` / `敬礼` / `收到` |
| 嘘 | `shush` / `嘘` / `安静` |

笑和哭来自桌面录屏，眼睛、嘴和牙缝按原画的深色线条加粗。好和敬礼是表情原图。嘘是 Donk 闭嘴的大图，不是塔菲。

帧数据在 `taffy_frames.bin`：按 `taffy_catalog.py` 的顺序拼接，每帧 1024 字节，128×64，`MONO_VLSB`（每字节的 bit0 是该页最上一行）。电脑上重画：

```bash
python3 firmware_esp32/tools/gen_taffy_frames.py
```

本机预览：用浏览器打开 `firmware_esp32/preview/index.html`。页面按 2.8 秒轮播，点表情或按数字键会停在那一帧动画上。

上板：把 `taffy_catalog.py`、`taffy_face.py`、`taffy_frames.bin`、`taffy_demo.py` 传到设备根目录（显示驱动仍用原来的 `oled_composer.py` 和 `vendor/`）。Thonny 打开 `taffy_demo.py` 按 F5。默认每 2.8 秒换一种表情。在 Shell 里输入上表的中文或英文就停在那一帧动画上，输入 `循环` 恢复轮播。

主程序跑着时，也可以往串口发一行带 `oled_cue` 的 JSON，例如 `{"oled_cue":"IDLE_BREATH","taffy":"cry"}`。`taffy` 为 `none` 时回到原来的眼神和底栏。主机如果每帧都下发状态且不带 `taffy` 字段，板子会保持上一次的表情。
