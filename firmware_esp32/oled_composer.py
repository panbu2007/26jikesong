"""RoboEyes draws into the SSD1309 framebuffer. The callback composes all layers before present()."""
import sys
import time

import framebuf
from machine import I2C, SPI, Pin
import pin_config as cfg

if "/vendor" not in sys.path:
    sys.path.append("/vendor")
import roboeyes
from hand_gestures import HandGesturePlayer
from ssd1309 import Display
from ufont import BMFont


def create_display(mode=cfg.OLED_DRIVER_MODE):
    if mode == cfg.SPI_7PIN:
        spi = SPI(1, baudrate=8_000_000, polarity=0, phase=0, sck=Pin(cfg.SCK), mosi=Pin(cfg.MOSI))
        return Display(spi=spi, cs=Pin(cfg.CS), dc=Pin(cfg.DC), rst=Pin(cfg.RES), flip=True)
    if mode == cfg.I2C_4PIN:
        bus = I2C(0, scl=Pin(cfg.SCL), sda=Pin(cfg.SDA), freq=400000)
        return Display(i2c=bus, address=cfg.I2C_ADDR, flip=True)
    raise ValueError("Unknown OLED_DRIVER_MODE")


class TitleStrip:
    """Cache glyphs on text changes. uFont needs width/height and a blit target."""
    height = 16

    def __init__(self, font, text):
        self.width = max(1, sum(8 if ord(c) < 128 else 16 for c in text))
        self.fb = framebuf.FrameBuffer(bytearray(self.width * 2), self.width, 16, framebuf.MONO_VLSB)
        self.blit = self.fb.blit
        font.text(self, text, 0, 0, color=1, color_type=0, show=False)


class OledComposer:
    def __init__(self, display):
        self.display, self.fb = display, display.monoFB
        self.font = BMFont("/vendor/unifont-14-12917-16.v3.bmf")
        self.label_area = framebuf.FrameBuffer(bytearray(88 * 2), 88, 16, framebuf.MONO_VLSB)
        self.state = {"mood": "DEFAULT", "spectrum": [0] * 6, "vol": 70, "title": "灵犀声场"}
        self.strip, self.label = None, None
        self.last_anim = "none"
        self.frame, self.dark = 0, None
        self._taffy = None
        self.gestures = HandGesturePlayer()
        self.eyes = roboeyes.RoboEyes(self.fb, 128, 42, frame_rate=25, on_show=self._present)
        self.eyes.eyes_width(30, 30)
        self.eyes.eyes_height(21, 21)
        self.eyes.eyes_radius(6, 6)
        self.eyes.eyes_spacing(16)
        self.eyes.position = roboeyes.DEFAULT
        self.eyes.set_auto_blinker(True, 4, 2)
        self.eyes.open()

    def wink(self):
        self.eyes.wink(left=True)
        self.eyes.set_auto_blinker(True, 4, 2)

    def anim_confused(self):
        self.eyes.confuse()

    def _restore_eyes(self):
        mood = self.state.get("mood", "DEFAULT")
        self.eyes.mood = getattr(roboeyes, mood, roboeyes.DEFAULT)
        self.eyes.position = roboeyes.E if mood == "CURIOUS" else roboeyes.DEFAULT

    def play_gesture(self, name, duration_ms=1900):
        """触发手势叠加动画并同步协调眼神。"""
        eye_cfg = self.gestures.trigger(name, duration_ms)
        if not eye_cfg:
            return False
        mood_name, ex, ey, eye_action = eye_cfg
        self.eyes.mood = getattr(roboeyes, mood_name, roboeyes.DEFAULT)
        self.eyes.eyeLxNext = ex
        self.eyes.eyeLyNext = ey
        if eye_action == "wink":
            self.wink()
        elif eye_action == "laugh":
            self.eyes.laugh()
        return True

    def _ensure_taffy(self):
        if self._taffy is False:
            return None
        if self._taffy is None:
            try:
                from taffy_face import TaffyFace
                self._taffy = TaffyFace()
            except (OSError, ImportError):
                self._taffy = False
                return None
        return self._taffy

    def apply(self, payload):
        previous_face = self.state.get("taffy") or "none"
        self.state.update(payload)
        if "taffy" in payload:
            expr = payload.get("taffy") or "none"
            if expr != "none":
                face = self._ensure_taffy()
                if not face or (expr != previous_face and not face.set(expr)):
                    expr = "none"
                elif isinstance(payload.get("taffy_elapsed_ms"), int):
                    face.sync(payload["taffy_elapsed_ms"])
            self.state["taffy"] = expr
        anim = payload.get("one_shot_anim", "none")
        if anim != self.last_anim:
            if self.gestures.supports(anim):
                self.play_gesture(anim)
            elif anim == "wink":
                self.wink()
            elif anim == "confused":
                self.anim_confused()
            elif anim == "laugh":
                self.eyes.laugh()
        self.last_anim = anim
        # 手势播放期间不让 12Hz 心跳覆盖手势联动的眼神位置和表情
        if not self.gestures.is_active():
            self._restore_eyes()

    def set_dark(self, dark):
        if dark != self.dark:
            self.display.write_cmd(self.display.CONTRAST_CONTROL)
            self.display.write_cmd(0x48 if dark else 0xAF)
            self.dark = dark

    def _present(self, eyes):
        self.frame += 1
        fb, state = self.fb, self.state
        expr = state.get("taffy") or "none"
        if expr != "none":
            face = self._ensure_taffy()
            if face and face.name == expr and face.blit(fb):
                self.display.present()
                return
        if state.get("rain_overlay"):
            for i in range(9):
                y = (self.frame * 2 + i * 13) % 42
                fb.vline((i * 29 + 5) % 128, y, 3, 1)

        # 1) 绘制手部动作叠加层；播完即恢复常规眼神
        _, just_ended = self.gestures.draw(fb)
        if just_ended:
            self._restore_eyes()

        # 2) 清空底栏 (y=42..63)，自然裁切从底边滑入/滑出的手部动画
        fb.fill_rect(0, 42, 128, 22, 0)

        # shush 手势期间暂让位，避免与中间隐私锁图标重叠
        if state.get("privacy_lock") and self.gestures.name != "shush":
            fb.fill_rect(53, 9, 22, 22, 0)
            fb.rect(59, 11, 10, 10, 1)
            fb.fill_rect(56, 18, 16, 11, 1)
            fb.vline(64, 21, 5, 0)

        progress = state.get("focus_progress")
        if state.get("oled_cue") == "FOCUS_TIMER":
            fb.rect(2, 3, 8, 8, 1)
            fb.vline(5, 4, 3, 1)
            fb.hline(5, 6, 3, 1)
        width = int(88 * progress) if progress is not None else state.get("vol", 70) * 88 // 100
        fb.hline(0, 45, width, 1)
        text = (state.get("toast") or state.get("title") or "灵犀声场")[:96]
        if self.label != text:
            self.strip, self.label, self.label_since = TitleStrip(self.font, text), text, time.ticks_ms()
        offset = 0
        if self.strip.width > 88:
            travel = self.strip.width - 88
            phase = time.ticks_diff(time.ticks_ms(), self.label_since) // 78 % (travel + 22)
            offset = min(travel, max(0, phase - 11))
        self.label_area.fill(0)
        self.label_area.blit(self.strip.fb, -offset, 0)
        fb.blit(self.label_area, 0, 48)
        for i, value in enumerate(state.get("spectrum", [0] * 6)):
            height = 1 + int(value) * 19 // 100
            fb.fill_rect(93 + i * 6, 64 - height, 4, height, 1)
        self.display.present()

    def update(self):
        self.eyes.update()
