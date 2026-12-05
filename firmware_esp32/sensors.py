"""Shared self-test and USB sampling path. HC-SR04 ECHO must be shifted to 3.3 V."""
import time
from machine import ADC, Pin, time_pulse_us

import pin_config as cfg


class Button:
    def __init__(self, pin, active):
        self.pin, self.active = pin, active
        self.raw = self.stable = pin.value()
        self.changed = time.ticks_ms()

    def pressed_edge(self, now):
        value = self.pin.value()
        if value != self.raw:
            self.raw, self.changed = value, now
        if value != self.stable and time.ticks_diff(now, self.changed) >= 20:
            self.stable = value
            return value == self.active
        return False


class Sensors:
    def __init__(self):
        self.trig = Pin(cfg.TRIG, Pin.OUT, value=0)
        self.echo = Pin(cfg.ECHO, Pin.IN, Pin.PULL_DOWN)
        self.adc = ADC(Pin(cfg.LIGHT_ADC))
        self.adc.atten(ADC.ATTN_11DB)
        self.clk = Pin(cfg.ENCODER_CLK, Pin.IN, Pin.PULL_UP)
        self.dt = Pin(cfg.ENCODER_DT, Pin.IN, Pin.PULL_UP)
        self.switch = Button(Pin(cfg.ENCODER_SW, Pin.IN, Pin.PULL_UP), 0)
        self.touch = Button(Pin(cfg.TOUCH_SIG, Pin.IN, Pin.PULL_DOWN), 1)
        self.count = self.last_count = 0
        self.last_turn = time.ticks_us()
        self.clk.irq(handler=self._turn, trigger=Pin.IRQ_FALLING)
        self.pending_tap = None
        self.vol = 70
        self.dist_cm, self.raw_adc, self.lux = 400.0, 0, 0
        self.presence, self.light_level = False, "DARK"

    def _turn(self, pin):
        now = time.ticks_us()
        if time.ticks_diff(now, self.last_turn) >= 1600:
            self.count += 1 if self.dt.value() else -1
            self.last_turn = now

    def sample_environment(self):
        before = self.presence, self.light_level
        self.trig.off()
        time.sleep_us(2)
        self.trig.on()
        time.sleep_us(10)
        self.trig.off()
        pulse = time_pulse_us(self.echo, 1, 24000)
        self.dist_cm = min(400.0, round(pulse * 0.01715, 1)) if pulse > 0 else 400.0
        self.raw_adc = self.adc.read_u16()
        self.lux = self.raw_adc * 1000 // 65535
        self.presence = self.dist_cm < cfg.PRESENCE_CM
        self.light_level = "DARK" if self.lux < cfg.DARK_LUX else "BRIGHT"
        return before != (self.presence, self.light_level)

    def events(self, now):
        events = []
        count = self.count
        if count != self.last_count:
            self.vol = max(0, min(100, self.vol + 2 * (count - self.last_count)))
            self.last_count = count
            events.append(self.packet("ENCODER_TURN"))
        if self.switch.pressed_edge(now):
            events.append(self.packet("ENCODER_PRESS"))
        if self.pending_tap is not None and time.ticks_diff(now, self.pending_tap) > cfg.DOUBLE_TAP_MS:
            self.pending_tap = None
            events.append(self.packet("TOUCH_TAP", "single_tap"))
        if self.touch.pressed_edge(now):
            if self.pending_tap is None:
                self.pending_tap = now
            else:
                self.pending_tap = None
                events.append(self.packet("TOUCH_TAP", "double_tap"))
        return events

    def packet(self, event="HEARTBEAT", tap_action="none"):
        return {"event": event, "presence": self.presence, "dist_cm": self.dist_cm,
                "lux": self.lux, "light_level": self.light_level, "vol": self.vol,
                "tap_action": tap_action}
