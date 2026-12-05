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
