# SynapBox 2.42寸 7针 SPI OLED (SSD1309/SSD1306) 点亮与塔菲待机动画测试
# 用法：将 taffy_frames.bin 与 taffy_catalog.py 上传至根目录后，在 Thonny 中按 F5 运行

from machine import Pin, SPI
import framebuf
import time

# ==================== 接线定义 (ESP32-S3 左侧排针连续 5 脚) ====================
# OLED GND           -> ESP32 GND
# OLED VDD / VCC     -> ESP32 3V3
# OLED CS            -> GPIO 10
# OLED DC            -> GPIO 9
# OLED RES / RST     -> GPIO 8
# OLED SDA / D1      -> GPIO 11 (MOSI)
# OLED SCK / D0      -> GPIO 12 (SCLK)
PIN_CS = 10
PIN_DC = 9
PIN_RES = 8
PIN_SDA = 11
PIN_SCK = 12


class SSD1309_SPI(framebuf.FrameBuffer):
    """零外部驱动依赖 128x64 SPI OLED 驱动，兼容 SSD1309 / SSD1306"""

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
            0x20, 0x02,  # 页寻址模式
            0xA1,        # 段重映射
            0xC8,        # 行扫描方向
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

    def show(self):
        for page in range(8):
            self.write_cmd(0xB0 | page)
            self.write_cmd(0x00)
            self.write_cmd(0x10)
            start = page * self.width
            self.write_data(self._mv[start : start + self.width])


def main():
    spi = SPI(1, baudrate=10_000_000, polarity=0, phase=0, sck=Pin(PIN_SCK), mosi=Pin(PIN_SDA))
    oled = SSD1309_SPI(128, 64, spi, dc=Pin(PIN_DC), res=Pin(PIN_RES), cs=Pin(PIN_CS))
    print("2.42 OLED initialized! Running Taffy standby demo...")

    try:
        from taffy_catalog import FRAME_BYTES, FRAME_TIMES, start_of
        start_frame = start_of("standby")
        holds = FRAME_TIMES["standby"]
        fh = open("taffy_frames.bin", "rb")
    except (ImportError, OSError):
        oled.fill(0)
        oled.text("SYNAPBOX OLED", 12, 20, 1)
        oled.text("Upload taffy_frames", 0, 38, 1)
        oled.show()
        return

    try:
        while True:
            for i, hold_ms in enumerate(holds):
                fh.seek((start_frame + i) * FRAME_BYTES)
                fh.readinto(oled.buffer)
                oled.show()
                time.sleep_ms(hold_ms)
    finally:
        fh.close()


if __name__ == "__main__":
    main()
