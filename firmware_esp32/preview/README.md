# 塔菲 · 128×64 OLED 像素动画

13 个表情，每个 16 帧。单个 GIF 保留原生 128×64 像素，逐帧时长与开发板一致。下载仓库后，可在浏览器打开 [本地预览页](index.html) 单独播放或轮播。

## 三个手势

![从左至右分别是塔菲的 OK、敬礼和 donk 嘘](gesture-motion.gif)

[👌 好](ok.gif) · [🫡 敬礼](salute.gif) · [🤫 donk 嘘](shush.gif) · [彩色设定与像素对照](gesture-designs.png)

## 十个表情

| 表情 | 动画 | 表情 | 动画 |
| --- | --- | --- | --- |
| 平静 | ![平静](idle.gif) | 笑 | ![笑](smile.gif) |
| 生气 | ![生气](angry.gif) | 哭 | ![哭](cry.gif) |
| 委屈 | ![委屈](pout.gif) | 惊讶 | ![惊讶](surprise.gif) |
| 喜欢 | ![喜欢](love.gif) | 晕 | ![晕](dizzy.gif) |
| 眨眼 | ![眨眼](wink.gif) | 害羞 | ![害羞](shy.gif) |

[笑、哭、晕的三版动态对照](motion-comparison.gif) · [彩色设定原图](../art/taffy/concepts/README.md) · [四格动作原画](../art/taffy/keyposes/README.md) · [208 张独立像素帧](../art/taffy/frames)

## 开发板播放

每帧占 1024 字节，整包 208 KiB，使用 SSD1309 的 `MONO_VLSB` 格式。帧包与同一版本的时序表配套使用。[帧包](../taffy_frames.bin) · [时序表](../taffy_catalog.py) · [上板与重新打包说明](../README.md#塔菲表情)
