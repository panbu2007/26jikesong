# SynapBox 2.42寸 7针 SPI OLED (SSD1309/SSD1306) 点亮与眼神动画测试
# 用法：在 Thonny 中打开本文件，按 F5 直接运行（零外部库依赖）

from machine import Pin, SPI
import framebuf
import time
import math

# ==================== 接线定义 (ESP32-S3 左侧排针连续 5 脚) ====================
# OLED GND           -> ESP32 GND
# OLED VDD / VCC     -> ESP32 3V3
# OLED CS            -> GPIO 10
# OLED DC            -> GPIO 9
# OLED RES / RST     -> GPIO 8
# OLED SDA / D1      -> GPIO 11 (MOSI)
# OLED SCK / D0      -> GPIO 12 (SCLK)
PIN_CS  = 10
PIN_DC  = 9
PIN_RES = 8
PIN_SDA = 11
PIN_SCK = 12


class SSD1309_SPI(framebuf.FrameBuffer):
    """零依赖 128x64 SPI OLED 驱动，兼容 SSD1309 / SSD1306"""

    def __init__(self, width, height, spi, dc, res, cs):
        self.width = width
        self.height = height
        self.spi = spi
        self.dc = dc
        self.res = res
        self.cs = cs
        self.dc.init(Pin.OUT, value=0)
        self.res.init(Pin.OUT, value=1)
        self.cs.init(Pin.OUT, value=1)

        self.buffer = bytearray((height // 8) * width)
        self._mv = memoryview(self.buffer)
        super().__init__(self.buffer, width, height, framebuf.MONO_VLSB)
        self._init_display()

    def write_cmd(self, cmd):
        self.cs(1)
        self.dc(0)
        self.cs(0)
        self.spi.write(bytearray([cmd]))
        self.cs(1)

    def write_data(self, buf):
        self.cs(1)
        self.dc(1)
        self.cs(0)
        self.spi.write(buf)
        self.cs(1)

    def _init_display(self):
        # SSD1309 必须执行硬件复位脉冲才能唤醒
        self.res(1)
        time.sleep_ms(5)
        self.res(0)
        time.sleep_ms(20)
        self.res(1)
        time.sleep_ms(20)

        for cmd in (
            0xAE,        # 关显示
            0xD5, 0x80,  # 时钟分频
            0xA8, 0x3F,  # 1/64 复用率
            0xD3, 0x00,  # 显示偏移 0
            0x40,        # 起始行 0
            0x8D, 0x14,  # 电荷泵使能 (兼容 SSD1306)
            0x20, 0x02,  # 页寻址模式 (兼容全部 2.42 寸屏控制器)
            0xA1,        # 段重映射 (左右方向，若反了改 0xA0)
            0xC8,        # 行扫描方向 (上下方向，若反了改 0xC0)
            0xDA, 0x12,  # COM 引脚配置
            0x81, 0xCF,  # 对比度
            0xD9, 0xF1,  # 预充电周期
            0xDB, 0x40,  # VCOMH 电压
            0xA4,        # 正常RAM显示
            0xA6,        # 正常黑白极性
            0xAF,        # 开显示
        ):
            self.write_cmd(cmd)
        self.fill(0)
        self.show()

    def contrast(self, val):
        self.write_cmd(0x81)
        self.write_cmd(max(1, min(255, val)))

    def show(self):
        for page in range(8):
            self.write_cmd(0xB0 | page)
            self.write_cmd(0x00)
            self.write_cmd(0x10)
            start = page * self.width
            self.write_data(self._mv[start : start + self.width])


def draw_round_eye(oled, cx, cy, w, h, pupil_dx=0):
    x0 = cx - w // 2
    y0 = cy - h // 2
    if h <= 4:
        oled.fill_rect(x0, cy - 1, w, 3, 1)
        return
    oled.fill_rect(x0 + 3, y0, w - 6, h, 1)
    oled.fill_rect(x0, y0 + 3, w, h - 6, 1)
    # 瞳孔高光挖空，增加灵动感
    px = cx + pupil_dx - 3
    py = cy - 3
    oled.fill_rect(px, py, 4, 4, 0)


def main():
    spi = SPI(1, baudrate=10_000_000, polarity=0, phase=0, sck=Pin(PIN_SCK), mosi=Pin(PIN_SDA))
    oled = SSD1309_SPI(128, 64, spi, dc=Pin(PIN_DC), res=Pin(PIN_RES), cs=Pin(PIN_CS))
    print("2.42 OLED initialized! Running SynapBox eye & spectrum demo...")

    t = 0
    while True:
        oled.fill(0)

        # 模拟自然眨眼与左右轻微注视
        blink = (t % 45 == 0) or (t % 45 == 1)
        eye_h = 3 if blink else 24
        gaze_x = int(4 * math.sin(t * 0.12))

        draw_round_eye(oled, 40, 24, 24, eye_h, gaze_x)
        draw_round_eye(oled, 88, 24, 24, eye_h, gaze_x)

        # 底部模拟实时声学频谱柱 + 状态栏
        oled.text("SYNAPBOX", 4, 54, 1)
        for i in range(6):
            bar_h = int(4 + 8 * abs(math.sin(t * 0.25 + i * 0.7)))
            bx = 82 + i * 7
            oled.fill_rect(bx, 62 - bar_h, 5, bar_h, 1)

        oled.show()
        t += 1
        time.sleep_ms(35)


if __name__ == "__main__":
    main()
