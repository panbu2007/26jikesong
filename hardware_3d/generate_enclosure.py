#!/usr/bin/env python3
"""
SynapBox (灵犀声场) — 参数化 3D 打印外壳生成器 v3 (一体坐顶快打版 · 摄像头自由俯仰结构)
========================================================================================
专为 Day 2 极速打印总装 (~1h10m 出白件) 与自由镜头俯仰调节定制：
1. 【极速单箱体 · 省时 45 分钟】全套精简为仅 4 个平贴 Z=0 零支撑零件 (总重 ~132g)，主箱体一体成型。
2. 【博朗 SK-4 左声盘·右控台屋顶】顶盖左侧 9.3mm 深圆槽稳嵌 Ø80.4→63.9×60.8mm 顶部出声蓝牙音箱
   (两侧带手指拎取凹弧，2 秒拎起按底键，朝天 100% 无损发声；镜头前方 0 遮挡！)；
   右侧竖向控台排布 丝绸大旋钮(隐藏螺母沉孔+2mm薄壁) + 金属触摸凹盘 + 光敏孔，编码器从右侧垂下天然避开摄像头。
3. 【摄像头 -25°~+15° 自由俯仰不卡壳】内部托架仅卡住摄像头底部 44.5×48mm 折叠夹 (带前后防滑挡点)，
   彻底取消上部头体侧夹，镜头前留 8.0mm 低头摆动距、头顶留 13.0mm 翘尾净空，前脸配 38×28mm 内 45° 广角视窗！
4. 【敞口式双通道装机】滑入前脸与盖顶盖前，正面与顶面双大敞口，170 孔面包板与 ESP32-S3 分离限位，背后双线并出。

用法：
  python generate_enclosure.py                  # 默认生成 2.42 寸 OLED 版全套 4 个 STL + 交互式 3D 预览网页
  python generate_enclosure.py --screen oled_154 # 若需切换其他屏幕尺寸可一键重出 03 黑色前脸
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh

m3d.set_circular_segments(64)

# ==============================================================================
# 🔧 核心参数区 (单位：毫米 mm)
# ==============================================================================
CONFIG = {
    # 1. 一体单箱体外部轮廓 (博朗收音机/电唱机黄金比例)
    "OUTER_W": 142.0,          # 左右总宽 X (左声盘 + 右控台，内净宽 136.4mm)
    "OUTER_D": 100.0,          # 前后总深 Y (前方零凸出，内净深 94.4mm)
    "CABINET_H": 116.0,        # 主箱体净高 Z (不含顶部 3.5mm 对位卡舌)
    "CORNER_R": 15.0,          # 四周博朗风大圆角半径
    "WALL": 2.8,               # 主箱体壁厚
    "CLEARANCE": 0.35,         # 3D 打印装配公差 (适配拓竹 H2D 0.4mm 喷嘴)

    # 2. 屋顶左区：顶部出声圆台蓝牙音箱参数 (底 Ø80.4mm -> 顶 Ø63.9mm × 高 60.8mm)
    "SPK_BOT_DIA": 80.4,
    "SPK_TOP_DIA": 63.9,
    "SPK_H": 60.8,
    "SPK_RADIAL_CLR": 0.65,    # 顶槽内径 Ø81.7mm (稳固不晃，双指一捏即起)
    "SPK_X": -22.5,            # 屋顶左声盘圆心 X
    "SPK_Y": 0.0,              # 屋顶左声盘圆心 Y
    "CTRL_X": 51.5,            # 屋顶右侧竖向控台轴线 X (天然避开中央 ±40.5mm 摄像头)

    # 3. 底部暗仓：分离式 170 孔面包板 + ESP32-S3
    "BB170_W": 47.5,
    "BB170_D": 35.5,
    "BB170_H": 10.5,
    "ESP32_W": 65.0,
    "ESP32_D": 28.0,

    # 4. 绿联 USB 免驱摄像头 (81×48×47mm) 自由俯仰仓参数
    "CAM_W": 81.0,             # 上部镜头横条宽
    "CAM_CLIP_W": 44.5,        # 下部折叠夹宽
    "CAM_CLIP_H": 19.5,        # 下部折叠夹+球头颈高
    "CAM_D": 48.0,             # 下部折叠夹深
    "CAM_HEAD_D": 26.0,        # 上部镜头头体厚
    "CAM_H": 47.0,             # 摄像头常态总高
    "CAM_PITCH_GAP_Y": 12.8,   # 镜头前留 12.8mm 俯仰低头摆动距 (满行程 -25° 大俯角拍桌面 0.00mm³ 零碰擦！)
    "CAM_LENS_OFFSET_X": 0.0,
    "CAM_LENS_FROM_TOP": 13.8,
    "CAM_DUAL_MIC_SPAN": 58.0,
    "CAM_VISOR_W": 38.0,       # 加宽防暗角跑道圆视窗宽
    "CAM_VISOR_H": 28.0,       # 加高支持 -25°~+15° 俯仰的广角视窗高

    # 5. 屏幕预设 (默认实领 2.42 寸 7 针 SPI OLED)
    "SCREEN_PRESET": "oled_242",

    # 6. 顶盖右侧交互开孔参数
    "ENCODER_SHAFT_DIA": 7.5,
    "TOUCH_WIN_DIA": 12.0,
    "LDR_PORT_DIA": 5.4,
}

SCREEN_PRESETS = {
    "oled_242": {"name": "2.42寸 OLED 屏 (7针SPI)", "win_w": 58.0, "win_h": 29.5, "pcb_w": 73.0, "pcb_h": 44.5},
    "oled_154": {"name": "1.54寸 OLED 屏",          "win_w": 38.0, "win_h": 21.0, "pcb_w": 43.5, "pcb_h": 41.0},
    "ips_190":  {"name": "1.9寸 IPS+ESP32一体板",    "win_w": 44.0, "win_h": 23.0, "pcb_w": 62.0, "pcb_h": 34.0},
    "ips_350":  {"name": "3.5寸 IPS 触摸一体板",     "win_w": 75.0, "win_h": 50.0, "pcb_w": 92.0, "pcb_h": 60.0},
    "minimal":  {"name": "无屏幕极简盲盒前脸",       "win_w": 0.0,  "win_h": 0.0,  "pcb_w": 0.0,  "pcb_h": 0.0},
}


# ==============================================================================
# 基础 CSG 几何原语辅助函数
# ==============================================================================
def rounded_rect_cs(w: float, d: float, r: float) -> m3d.CrossSection:
    r = max(0.5, min(r, w / 2 - 0.1, d / 2 - 0.1))
    pts = []
    segs_corner = 16
    corners = [
        ( w / 2 - r,  d / 2 - r, 0.0),
        (-w / 2 + r,  d / 2 - r, math.pi / 2),
        (-w / 2 + r, -d / 2 + r, math.pi),
        ( w / 2 - r, -d / 2 + r, 3 * math.pi / 2),
    ]
    for cx, cy, start_a in corners:
        for i in range(segs_corner + 1):
            a = start_a + (math.pi / 2) * (i / segs_corner)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return m3d.CrossSection([pts])


def rounded_box_z(w: float, d: float, h: float, r: float, z0: float = 0.0, x: float = 0.0, y: float = 0.0) -> m3d.Manifold:
    return rounded_rect_cs(w, d, r).extrude(h).translate((x, y, z0))


def box_centered_xy(w: float, d: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0) -> m3d.Manifold:
    return m3d.Manifold.cube((w, d, h), False).translate((x - w / 2, y - d / 2, z0))


def cyl_z(dia: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0, dia_top: float | None = None) -> m3d.Manifold:
    r1 = dia / 2.0
    r2 = r1 if dia_top is None else dia_top / 2.0
    return m3d.Manifold.cylinder(h, r1, r2, 64, False).translate((x, y, z0))


def stadium_slot_y(w: float, h: float, length: float, x: float = 0.0, y0: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    r = min(w, h) / 2.0 - 0.05
    return rounded_rect_cs(w, h, r).extrude(length).rotate((-90.0, 0.0, 0.0)).translate((x, y0, z))


def stadium_slot_x(d_y: float, h_z: float, length_x: float, x0: float = 0.0, y: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    r = min(d_y, h_z) / 2.0 - 0.05
    return rounded_rect_cs(d_y, h_z, r).extrude(length_x).rotate((90.0, 0.0, 90.0)).translate((x0, y, z))


def manifold_to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh_data = m.to_mesh()
    verts = np.array(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.array(mesh_data.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


# ==============================================================================
# 4 件免支撑核心零件构建器
# ==============================================================================
def build_01_unibody_cabinet(cfg: dict) -> tuple[m3d.Manifold, dict]:
    """
    Part 1: 一体式主箱体 (白色 PLA · 平贴 Z=0 免支撑 · ~50 分钟极速打印)
    前向为 -Y (-50mm)，后向为 +Y (+50mm)
    内置：
      - 正面 U 型黑色前脸滑槽 (宽 130mm，滑出后整个正面大敞口直通底仓！)
      - 上层自由俯仰摄像头 45° 双悬臂底座卡槽 (仅锁 44.5×48mm 折叠夹，前留 8mm 摆动距、顶留 13mm 净空、无上侧夹！)
      - 下层分离式 170 孔面包板定位框 + ESP32-S3 横向槽 + 双绕线防拉扯柱 + 背部双 USB 出线孔
      - 顶部左/右/后三枚 45° 斜托对位卡舌，与 02 声学顶盖严丝合缝插合
    """
    W = cfg["OUTER_W"]
    D = cfg["OUTER_D"]
    H = cfg["CABINET_H"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    floor_h = 3.0

    outer = rounded_box_z(W, D, H, R, 0.0)
    cavity = rounded_box_z(W - 2 * wall, D - 2 * wall, H - floor_h + 1.0, R - wall, floor_h)

    # 1. 正面 (-Y) 抽拉前脸 U 型导轨与可视大敞口 (直通顶口 Z=H，零悬空桥接)
    fp_w = W - 2 * wall - 6.4                  # 130.0 mm
    fp_slot_w = fp_w + 2 * clr                 # 130.7 mm
    fp_slot_t = 2.6 + 2 * clr                  # 3.3 mm
    front_open_w = fp_w - 7.0                  # 123.0 mm 正面超大开口 (手可直接伸入底仓摆板插线！)
    slot_y_center = -D / 2.0 + wall + 1.8      # -45.4 mm (前脸背面在 Y = -43.75 mm)

    front_cutout = box_centered_xy(front_open_w, wall + 8.0, H, 0.0, -D / 2.0 + wall / 2.0, floor_h + 2.6)
    rail_block_l = box_centered_xy(9.5, 7.5, H - floor_h + 0.4, -(fp_slot_w / 2.0 + 1.2), -D / 2.0 + wall + 3.5, floor_h - 0.4)
    rail_block_r = box_centered_xy(9.5, 7.5, H - floor_h + 0.4, +(fp_slot_w / 2.0 + 1.2), -D / 2.0 + wall + 3.5, floor_h - 0.4)
    rail_bottom = box_centered_xy(fp_slot_w + 8.0, 7.5, 3.0, 0.0, -D / 2.0 + wall + 3.5, floor_h - 0.4)
    fp_groove = box_centered_xy(fp_slot_w, fp_slot_t, H + 5.0, 0.0, slot_y_center, floor_h + 1.0)

    # 2. 自由俯仰摄像头托架 (cam_shelf_z = 56.0mm -> 上方留足 60.0mm 给 47mm 摄像头 = +13.0mm 翘尾净空！)
    # 前脸内面在 Y = -43.75mm；留出 CAM_PITCH_GAP_Y = 8.0mm 低头前摆空间 -> 底座前缘定在 y_clip_front = -35.75mm！
    # 承重斜台从 y_shelf_start = -29.0mm 向后延伸至 y_clip_back = +13.25mm (深 42.25mm 稳托 48mm 底座，前留 14.75mm 给 2.42寸OLED！)
    cam_shelf_z = 56.0
    fp_back_y = slot_y_center + fp_slot_t / 2.0                    # -43.75 mm
    y_clip_front = fp_back_y + cfg["CAM_PITCH_GAP_Y"]              # -30.95 mm
    y_clip_back = y_clip_front + cfg["CAM_D"] + 1.2                # +18.25 mm (后方仍留足 29mm 走线空间！)
    y_shelf_start = -25.5
    shelf_len_y = y_clip_back - y_shelf_start                      # 43.75 mm

    clip_w_clear = cfg["CAM_CLIP_W"] + 2 * 1.1                     # 46.7 mm
    inner_half_w = (W - 2 * wall) / 2.0                            # 68.2 mm
    ledge_x_inner = 13.0                                           # 中央留 26.0mm 宽直通槽
    z_top = cam_shelf_z

    # 采用【前后双独立实心 45° 连壁斜撑座】：
    #   - 前承重斜座：Y = [y_clip_front - 2.6, y_clip_front + 8.4] (厚 11.0mm，完整托住前防滑挡块与底座前端)
    #   - 后承重斜座：Y = [y_clip_back - 8.0,  y_clip_back + 3.6]  (厚 11.6mm，完整托住底座后端与后防退挡块)
    # 彻底消除任何中空水平顶面或悬空挑台！每个斜座都是 100% 实心生根于侧壁与底板的纯 45° 三角台，零支撑极速打印！
    y_f0, y_f1 = y_clip_front - 2.6, y_clip_front + 8.4
    y_r0, y_r1 = y_clip_back - 8.0, y_clip_back + 3.6

    addons = rail_block_l + rail_block_r + rail_bottom
    for sign in (-1.0, +1.0):
        x_wall = sign * (inner_half_w + 1.6)
        x_root = sign * (ledge_x_inner + (z_top - 2.2 - floor_h))  # ±63.8 mm (严格 45° 斜坡直落底板并融合侧壁)
        x_tip = sign * ledge_x_inner
        x_clip_stop = sign * (clip_w_clear / 2.0)

        pillar_poly = [
            (x_wall, floor_h - 0.2),
            (x_root, floor_h - 0.2),
            (x_tip, z_top - 2.2),
            (x_tip, z_top),
            (x_wall, z_top),
        ]
        pillar_cs = m3d.CrossSection([pillar_poly], m3d.FillRule.EvenOdd)

        # 前后两座实心 45° 连壁承重台
        front_pillar = pillar_cs.extrude(y_f1 - y_f0).rotate((90.0, 0.0, 0.0)).translate((0.0, y_f1, 0.0))
        rear_pillar = pillar_cs.extrude(y_r1 - y_r0).rotate((90.0, 0.0, 0.0)).translate((0.0, y_r1, 0.0))

        # 底座左右侧限位墙 (分别长在前后两座承重台正上方，零悬空)
        guide_w = abs(x_wall - x_clip_stop)
        guide_cx = (x_wall + x_clip_stop) / 2.0
        lower_guide_f = box_centered_xy(guide_w, y_f1 - y_f0, 11.9, guide_cx, (y_f0 + y_f1) / 2.0, z_top - 0.4)
        lower_guide_r = box_centered_xy(guide_w, y_r1 - y_r0, 11.9, guide_cx, (y_r0 + y_r1) / 2.0, z_top - 0.4)

        # 底座前防滑挡点 (完全坐落在 front_pillar 顶面 y_f0..y_clip_front 上，0% 悬挑！)
        front_lug_w = abs(x_clip_stop - x_tip)
        front_lug_cx = (x_clip_stop + x_tip) / 2.0
        front_stop = box_centered_xy(front_lug_w, 2.4, 6.9, front_lug_cx, y_clip_front - 1.2, z_top - 0.4)

        # 底座后防退挡点 (完全坐落在 rear_pillar 顶面 y_clip_back..y_r1 上，0% 悬挑！)
        rear_stop = box_centered_xy(front_lug_w + 5.0, 3.4, 9.9, sign * (ledge_x_inner + 7.0), y_clip_back + 1.7, z_top - 0.4)

        addons = addons + front_pillar + rear_pillar + lower_guide_f + lower_guide_r + front_stop + rear_stop

    clip_inner = rounded_box_z(W - 2.0, D - 2.0, H - 0.2, R - 1.0, floor_h - 0.2)
    body = (outer - cavity) + (addons ^ clip_inner) - front_cutout - fp_groove

    # 3. 底板分离式电控限位槽 (完美避开两侧斜坡脚 X=±54.5mm 与前脸 OLED 区域)
    rib_h = 2.2
    rib_t = 1.8
    # (a) 中左区：170 孔迷你面包板 (47.5×35.5mm) 四角 L 型定位框 (中心 X=-25.0, Y=-5.0 -> X=[-50, 0], Y=[-23.8, +13.8])
    bb_in_w, bb_in_d = 50.0, 37.6
    bb_cx, bb_cy = -25.0, -5.0
    bb_outer = box_centered_xy(bb_in_w + 2 * rib_t, bb_in_d + 2 * rib_t, rib_h + 0.4, bb_cx, bb_cy, floor_h - 0.4)
    bb_inner = box_centered_xy(bb_in_w, bb_in_d, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.1)
    bb_cross_gap = (
        box_centered_xy(bb_in_w - 14.0, bb_in_d + 2 * rib_t + 2.0, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.1)
        + box_centered_xy(bb_in_w + 2 * rib_t + 2.0, bb_in_d - 12.0, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.1)
    )
    bb_cradle = bb_outer - bb_inner - bb_cross_gap

    # (b) 后排区：ESP32-S3-N16R8 横向平放槽 (中心 X=-16.0, Y=+31.5 -> X=[-48.5, +16.5], Y=[+17.5, +45.5]，右留 50mm 插 Type-C 头！)
    esp_front_rib = box_centered_xy(60.0, rib_t, rib_h + 0.4, -16.0, 16.2, floor_h - 0.4)
    esp_left_stop = box_centered_xy(rib_t, 16.0, rib_h + 0.4, -50.2, 31.5, floor_h - 0.4)

    # (c) 中右盘线区：双防拉扯绕线柱 (X=+24, +39, Y=-4.0，处于前后开阔地带，完全不挡右侧 Type-C 直插！)
    post_1 = cyl_z(6.2, 15.4, 22.0, -4.0, floor_h - 0.4)
    post_2 = cyl_z(6.2, 15.4, 37.0, -4.0, floor_h - 0.4)

    body = body + bb_cradle + esp_front_rib + esp_left_stop + post_1 + post_2

    # 4. 背部 (+Y = +50mm) 右下角双 USB 并排出线拱门 + 后侧壁隐蔽散热竖槽
    rear_cable_exit = stadium_slot_y(18.0, 12.5, wall + 4.0, 36.0, D / 2.0 - wall - 1.5, floor_h + 6.2)
    body = body - rear_cable_exit

    for sx in (-W / 2.0 - 1.5, W / 2.0 - wall - 1.5):
        for k in range(3):
            body = body - stadium_slot_x(3.0, 26.0, wall + 3.0, sx, 16.0 + k * 8.5, 28.0)

    # 5. 顶部 (Z = H) 左、右、后三枚 45° 斜托子母对位卡舌 (免支撑直扣 02 声学顶盖)
    tongue_t = 2.0
    tongue_h = 3.4
    inset = wall + clr

    def make_corbel_tab_x(sign_x: float, y_center: float, length_y: float) -> m3d.Manifold:
        x_tab_center = sign_x * (W / 2.0 - inset - tongue_t / 2.0)
        x_wall_anchor = sign_x * (W / 2.0 - wall + 0.9)
        tongue = box_centered_xy(tongue_t, length_y, tongue_h + 0.6, x_tab_center, y_center, H - 0.6)
        corbel = (
            box_centered_xy(1.0, length_y, 0.5, x_wall_anchor, y_center, H - 3.4)
            + box_centered_xy(abs(x_wall_anchor - x_tab_center) + tongue_t + 0.4, length_y, 0.5, (x_wall_anchor + x_tab_center) / 2.0, y_center, H - 0.5)
        ).hull()
        return tongue + corbel

    tab_l = make_corbel_tab_x(-1.0, 0.0, 40.0)
    tab_r = make_corbel_tab_x(+1.0, 0.0, 40.0)
    y_tab_center = D / 2.0 - inset - tongue_t / 2.0
    y_wall_anchor = D / 2.0 - wall + 0.9
    tab_b = (
        box_centered_xy(56.0, tongue_t, tongue_h + 0.6, 0.0, y_tab_center, H - 0.6)
        + (
            box_centered_xy(56.0, 1.0, 0.5, 0.0, y_wall_anchor, H - 3.4)
            + box_centered_xy(56.0, abs(y_wall_anchor - y_tab_center) + tongue_t + 0.4, 0.5, 0.0, (y_wall_anchor + y_tab_center) / 2.0, H - 0.5)
        ).hull()
    )
    body = body + tab_l + tab_r + tab_b

    meta = {
        "fp_w": fp_w,
        "fp_h": H - floor_h - 3.8,      # 109.2 mm
        "fp_z0": floor_h + 1.0,         # 4.0 mm
        "cam_shelf_z": cam_shelf_z,     # 56.0 mm
        "slot_y_center": slot_y_center, # -45.4 mm
        "y_clip_front": y_clip_front,   # -35.75 mm
    }
    return body, meta


def build_02_top_deck_lid(cfg: dict) -> m3d.Manifold:
    """
    Part 2: 博朗电唱机风「左声盘 · 右控台」一体顶盖 (白色 PLA · 正面朝上平贴 Z=0 免支撑打印 · ~18 分钟)
    设计亮点：
      - 底面平贴 Z=0 (除三道 2.85mm 窄对位盲槽外 100% 平底)，零偷占箱内摄像头空间！
      - 左区 (X=-22.5, Y=0)：雕塑感圆台座圈 + 下沉浅盘构成 9.3mm 深 Ø81.7mm 音箱卡槽，前后双侧带指捏弧口，2 秒拎起音箱按底键！
      - 右区 (X=+51.5)：前排大旋钮 (自带 Ø23mm 螺母隐藏沉孔，剩余 2.0mm 壁厚轻松锁紧螺母) + 中排触摸凹盘 + 后排光敏孔！
    """
    W = cfg["OUTER_W"]
    D = cfg["OUTER_D"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    deck_h = 4.2  # 加厚至 4.2mm 以容纳底部 3.7mm 对位盲槽而不穿透顶面

    lid = rounded_box_z(W, D, deck_h, R, 0.0)

    # 1. 左区：圆形蓝牙音箱专属电唱机式声盘座圈 (总槽深 = 下沉 1.8mm + 上凸圈 7.5mm = 9.3mm 深！)
    sx, sy = cfg["SPK_X"], cfg["SPK_Y"]
    pocket_d = cfg["SPK_BOT_DIA"] + 2.0 * cfg["SPK_RADIAL_CLR"]  # Ø81.7 mm
    ring_outer_bot = pocket_d + 2.0 * 4.2                        # Ø90.1 mm
    ring_outer_top = pocket_d + 2.0 * 2.2                        # Ø86.1 mm (外圈优雅斜收，完美呼应圆台音箱锥度！)
    ring_h = 7.5

    bezel_ring = cyl_z(ring_outer_bot, ring_h, sx, sy, deck_h - 0.1, dia_top=ring_outer_top)
    # 严格约束在顶盖外轮廓以内
    bezel_ring = bezel_ring ^ rounded_box_z(W - 0.8, D - 0.8, deck_h + ring_h + 1.0, R - 0.4, 0.0)
    lid = lid + bezel_ring

    # 挖出 9.3mm 深的音箱卡槽 (底面在 Z = 2.4mm) + 口部微扩导角
    spk_well = cyl_z(pocket_d, ring_h + 2.5, sx, sy, 2.4)
    spk_flare = cyl_z(pocket_d, 1.5, sx, sy, deck_h + ring_h - 1.4, dia_top=pocket_d + 2.0)
    # 前后两侧边缘做双指拎取U型浅弧缺口 + 充电线避让口 (手指一捏即可拎起音箱按底部电源键！)
    grip_front = stadium_slot_y(26.0, 12.0, 16.0, sx, sy - ring_outer_bot / 2.0 - 2.0, deck_h + ring_h + 0.5)
    grip_back = stadium_slot_y(26.0, 12.0, 16.0, sx, sy + ring_outer_bot / 2.0 - 14.0, deck_h + ring_h + 0.5)
    lid = lid - spk_well - spk_flare - grip_front - grip_back

    # 2. 右侧竖向控台 (X = +51.5 mm)
    cx = cfg["CTRL_X"]
    knob_y = -21.0
    touch_y = +12.0
    ldr_y = +33.0

    # (a) 旋转编码器孔 (Ø7.5mm 贯穿) + 顶面 Ø23mm 沉台向下挖至 Z=2.0mm (既隐藏 M7 螺母，又保证 2.0mm 薄壁好拧螺母！)
    lid = lid - cyl_z(cfg["ENCODER_SHAFT_DIA"], deck_h + 4.0, cx, knob_y, -1.0)
    lid = lid - cyl_z(23.0, deck_h + 2.0, cx, knob_y, 2.0)

    # (b) 金属触摸模块窗 (顶面 Ø22mm 盲操微凹环 + 中心 Ø12mm 触窗)
    tactile_dish = cyl_z(22.0, 0.7, cx, touch_y, deck_h - 0.65) - cyl_z(18.0, 0.9, cx, touch_y, deck_h - 0.75)
    touch_hole = cyl_z(cfg["TOUCH_WIN_DIA"], deck_h + 4.0, cx, touch_y, -1.0)
    lid = lid - tactile_dish - touch_hole

    # (c) 光敏电阻采光孔 (Ø5.4mm 顶面漏斗扩口采光)
    ldr_hole = cyl_z(cfg["LDR_PORT_DIA"], deck_h + 4.0, cx, ldr_y, -1.0)
    ldr_funnel = cyl_z(cfg["LDR_PORT_DIA"], 1.4, cx, ldr_y, deck_h - 1.3, dia_top=cfg["LDR_PORT_DIA"] + 2.6)
    lid = lid - ldr_hole - ldr_funnel

    # 3. 底面 (Z = 0..3.8mm) 左、右、后三道子母对位盲槽 (槽宽 2.85mm，Bambu H2D 零支撑直接桥接封顶！)
    slot_t = 2.0 + 2 * clr + 0.15  # 2.85 mm
    slot_d = 3.4 + 0.35            # 3.75 mm (< deck_h 4.2mm? 注意左槽在音箱圆环外侧 X = -66.85mm，此处 Z 顶高达到 11.7mm 极厚实！右槽在 X = +66.85mm，加一圈顶面压边条或控制在 Z=3.65mm 留 0.55mm 顶皮 -> 更稳：把 deck_h 设为 4.6mm，编码器沉台仍留 Z=2.0mm！)
    # 立即加厚 deck_h 边缘或直接采用 deck_h = 4.6mm 保底留足 0.85mm 实心顶层！
    lid_thick = rounded_box_z(W, D, 4.6, R, 0.0)
    bezel_ring2 = cyl_z(ring_outer_bot, ring_h, sx, sy, 4.5, dia_top=ring_outer_top) ^ rounded_box_z(W - 0.8, D - 0.8, 15.0, R - 0.4, 0.0)
    lid2 = lid_thick + bezel_ring2 - cyl_z(pocket_d, ring_h + 3.0, sx, sy, 2.8) - cyl_z(pocket_d, 1.5, sx, sy, 4.6 + ring_h - 1.4, dia_top=pocket_d + 2.0)
    lid2 = lid2 - stadium_slot_y(26.0, 12.0, 16.0, sx, sy - ring_outer_bot / 2.0 - 2.0, 4.6 + ring_h + 0.5)
    lid2 = lid2 - stadium_slot_y(26.0, 12.0, 16.0, sx, sy + ring_outer_bot / 2.0 - 14.0, 4.6 + ring_h + 0.5)
    lid2 = lid2 - cyl_z(cfg["ENCODER_SHAFT_DIA"], 8.0, cx, knob_y, -1.0) - cyl_z(23.0, 5.0, cx, knob_y, 2.0)
    lid2 = lid2 - (cyl_z(22.0, 0.7, cx, touch_y, 4.6 - 0.65) - cyl_z(18.0, 0.9, cx, touch_y, 4.6 - 0.75)) - cyl_z(cfg["TOUCH_WIN_DIA"], 8.0, cx, touch_y, -1.0)
    lid2 = lid2 - cyl_z(cfg["LDR_PORT_DIA"], 8.0, cx, ldr_y, -1.0) - cyl_z(cfg["LDR_PORT_DIA"], 1.4, cx, ldr_y, 4.6 - 1.3, dia_top=cfg["LDR_PORT_DIA"] + 2.6)

    slot_inset_x = W / 2.0 - (wall + clr + 1.0)
    slot_inset_y = D / 2.0 - (wall + clr + 1.0)
    groove_l = box_centered_xy(slot_t, 41.2, 3.75 + 0.5, -slot_inset_x, 0.0, -0.5)
    groove_r = box_centered_xy(slot_t, 41.2, 3.75 + 0.5, +slot_inset_x, 0.0, -0.5)
    groove_b = box_centered_xy(57.2, slot_t, 3.75 + 0.5, 0.0, +slot_inset_y, -0.5)
    lid2 = lid2 - groove_l - groove_r - groove_b

    return lid2


def build_03_front_faceplate(cfg: dict, cab_meta: dict) -> m3d.Manifold:
    """
    Part 3: 抽拉式一体黑广角前脸面板 (黑色 PLA · 正面朝下平贴 Z=0 打印 · ~13 分钟快打)
    升级：镜头窗扩至 38×28mm 并在内侧做 45° 喇叭广角扩口，支持摄像头 -25° 大俯角拍近处桌面不挡视野！
    """
    fp_w = cab_meta["fp_w"]
    fp_h = cab_meta["fp_h"]
    fp_t = 2.6

    plate = box_centered_xy(fp_w, fp_h, fp_t, 0.0, 0.0, 0.0)

    # 1. 上半区：广角防遮挡镜头窗 (中心适度下移 1.8mm 照顾下俯视角，背面做 45° 扩口免支撑！)
    lens_world_z = cab_meta["cam_shelf_z"] + cfg["CAM_H"] - cfg["CAM_LENS_FROM_TOP"] - 1.8
    fp_center_world_z = cab_meta["fp_z0"] + fp_h / 2.0
    lens_local_y = lens_world_z - fp_center_world_z
    lens_local_x = cfg["CAM_LENS_OFFSET_X"]

    vw, vh = cfg["CAM_VISOR_W"], cfg["CAM_VISOR_H"]
    visor_hole = rounded_rect_cs(vw, vh, vh / 2.0 - 0.1).extrude(fp_t + 2.0).translate((lens_local_x, lens_local_y, -1.0))
    # 背面 (Z = 0.8..2.6mm) 45° 扩口倒角 (朝上开口，100% 零悬空)
    visor_bevel = (
        rounded_rect_cs(vw, vh, vh / 2.0 - 0.1).extrude(0.2).translate((lens_local_x, lens_local_y, 0.8))
        + rounded_rect_cs(vw + 4.0, vh + 4.0, (vh + 4.0) / 2.0 - 0.1).extrude(0.2).translate((lens_local_x, lens_local_y, fp_t + 0.05))
    ).hull()

    mic_span_half = cfg["CAM_DUAL_MIC_SPAN"] / 2.0
    mic_l = cyl_z(4.4, fp_t + 2.0, lens_local_x - mic_span_half, lens_local_y + 1.8, -1.0)
    mic_r = cyl_z(4.4, fp_t + 2.0, lens_local_x + mic_span_half, lens_local_y + 1.8, -1.0)
    plate = plate - visor_hole - visor_bevel - mic_l - mic_r

    # 2. 下半区：2.42 寸 OLED 视窗 + 背面四角 L 型定位框 (留排针焊点缺口)
    preset = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]
    if preset["win_w"] > 0 and preset["win_h"] > 0:
        bottom_zone_top = (cab_meta["cam_shelf_z"] - 2.0) - fp_center_world_z
        bottom_zone_bot = -fp_h / 2.0 + 3.0
        scr_y = (bottom_zone_top + bottom_zone_bot) / 2.0
        scr_hole = rounded_rect_cs(preset["win_w"], preset["win_h"], 2.2).extrude(fp_t + 2.0).translate((0.0, scr_y, -1.0))
        plate = plate - scr_hole

        outer_frame = rounded_rect_cs(preset["pcb_w"] + 3.6, preset["pcb_h"] + 3.6, 2.0).extrude(2.2).translate((0.0, scr_y, fp_t))
        inner_frame = rounded_rect_cs(preset["pcb_w"] + 0.8, preset["pcb_h"] + 0.8, 1.0).extrude(2.6).translate((0.0, scr_y, fp_t - 0.1))
        pin_relief = box_centered_xy(28.0, preset["pcb_h"] + 6.0, 2.8, 0.0, scr_y, fp_t - 0.1)
        plate = plate + (outer_frame - inner_frame - pin_relief)

    return plate


def build_04_control_knob(cfg: dict) -> m3d.Manifold:
    """
    Part 4: 博朗风 36 齿防滑滚花大旋钮帽 (Ø30×15mm，丝绸银/金 PLA Silk · 顶面朝下平贴 Z=0 · ~10 分钟)
    """
    knob_d = 30.0
    knob_h = 15.0
    inv_body = cyl_z(knob_d - 2.4, 1.5, 0.0, 0.0, 0.0, dia_top=knob_d) + cyl_z(knob_d, knob_h - 1.5, 0.0, 0.0, 1.5)
    for i in range(36):
        ang = 2 * math.pi * i / 36
        gx = (knob_d / 2.0) * math.cos(ang)
        gy = (knob_d / 2.0) * math.sin(ang)
        inv_body = inv_body - cyl_z(1.3, knob_h - 2.2, gx, gy, 1.6)
    inv_body = inv_body - box_centered_xy(2.0, 9.0, 0.8, 0.0, -knob_d / 2.0 + 6.5, -0.05)
    skirt_cut = cyl_z(knob_d - 5.6, knob_h - 4.0, 0.0, 0.0, 4.5) - cyl_z(11.6, knob_h, 0.0, 0.0, 0.0)
    shaft_hole = cyl_z(6.25, knob_h - 2.5, 0.0, 0.0, 3.0)
    d_flat = box_centered_xy(7.0, 2.0, knob_h - 2.5, 0.0, 6.25 / 2.0 - 0.55, 3.0)
    return inv_body - skirt_cut - (shaft_hole - d_flat)


def build_tilted_camera_ghost(cfg: dict, cab_meta: dict, pitch_deg: float = 0.0) -> m3d.Manifold:
    """构建绕球头转轴俯仰旋转 pitch_deg 度 (负数为低头俯拍桌面，正数为抬头仰拍) 的真实摄像头实体"""
    cam_y0 = cab_meta["y_clip_front"] + 0.2
    cam_z0 = cab_meta["cam_shelf_z"] + 0.05
    clip = box_centered_xy(cfg["CAM_CLIP_W"], cfg["CAM_D"], cfg["CAM_CLIP_H"], 0.0, cam_y0 + cfg["CAM_D"] / 2.0, cam_z0)

    # 球头转轴位于折叠夹前上部 (Y = cam_y0 + 13.0, Z = cam_z0 + CAM_CLIP_H)
    pivot_y = cam_y0 + 13.0
    pivot_z = cam_z0 + cfg["CAM_CLIP_H"]
    head_h = cfg["CAM_H"] - cfg["CAM_CLIP_H"]
    # 在转轴局部坐标下构建摄像头头体，绕 X 轴旋转 pitch_deg (manifold3d 绕 X 正转: +Y 向 +Z 转，即 pitch_deg > 0 为前脸低头俯视！)
    # 核对右手定则：X 向右，Y 向后(+Y)，Z 向上(+Z)。绕 +X 旋转 +θ：y' = y cosθ - z sinθ, z' = y sinθ + z cosθ。
    # 头体前脸在 y < 0 (-13mm)，当 θ < 0 (如 -25°) 时：前脸 z' = (-13)*sin(-25°) > 0 (抬头)；当 θ > 0 (+25°) 时：前脸 z' < 0 (低头俯视桌面)！
    head_local = box_centered_xy(cfg["CAM_W"], cfg["CAM_HEAD_D"], head_h, 0.0, 0.0, 0.0)
    # pitch_deg 传入约定：负值表示镜头低头俯拍 (-25° -> rot_x = +25°)
    rot_x = -pitch_deg
    head_tilted = head_local.rotate((rot_x, 0.0, 0.0)).translate((0.0, pivot_y, pivot_z))
    return clip + head_tilted


# ==============================================================================
# 生成独立可离线交互的 Three.js 3D 预览器 (支持实时拖动摄像头俯仰角滑块！)
# ==============================================================================
def export_interactive_html(assembled_parts: list[dict], cfg: dict, out_html: Path) -> None:
    payload = []
    for p in assembled_parts:
        tm: trimesh.Trimesh = p["mesh"]
        payload.append({
            "name": p["name"],
            "color": p["color"],
            "opacity": p.get("opacity", 1.0),
            "explode_dz": p.get("explode_dz", 0.0),
            "explode_dy": p.get("explode_dy", 0.0),
            "is_ghost": p.get("is_ghost", False),
            "verts": np.round(tm.vertices, 2).flatten().tolist(),
            "faces": tm.faces.flatten().tolist(),
        })

    data_json = json.dumps(payload, separators=(",", ":"))
    preset_name = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]["name"]

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<title>SynapBox v3 一体坐顶快打版 · 3D 打印结构预览器</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0f1217; color: #eceff4; font-family: system-ui, -apple-system, sans-serif; overflow: hidden; }}
  #canvas-wrap {{ width: 100vw; height: 100vh; }}
  .panel {{
    position: fixed; top: 20px; left: 20px; width: 340px;
    background: rgba(22, 27, 36, 0.90); backdrop-filter: blur(12px);
    border: 1px solid rgba(255,255,255,0.12); border-radius: 14px; padding: 18px;
    box-shadow: 0 12px 36px rgba(0,0,0,0.45); z-index: 10;
  }}
  h1 {{ font-size: 16px; font-weight: 700; margin-bottom: 4px; color: #fff; }}
  .sub {{ font-size: 12px; color: #9aa5b4; margin-bottom: 14px; line-height: 1.5; }}
  .ctrl {{ margin-bottom: 12px; }}
  .ctrl label {{ display: flex; justify-content: space-between; font-size: 12px; color: #cbd5e1; margin-bottom: 5px; }}
  input[type=range] {{ width: 100%; accent-color: #38bdf8; cursor: pointer; }}
  .row {{ display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; }}
  button {{
    flex: 1; padding: 7px 10px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15);
    background: #232936; color: #e2e8f0; font-size: 12px; cursor: pointer; transition: 0.15s;
  }}
  button:hover, button.active {{ background: #0284c7; border-color: #38bdf8; color: #fff; }}
  .legend {{ margin-top: 14px; padding-top: 12px; border-top: 1px solid rgba(255,255,255,0.1); font-size: 11.5px; color: #94a3b8; line-height: 1.7; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
</style>
</head>
<body>
<div class="panel">
  <h1>SynapBox v3 · 一体坐顶极速版</h1>
  <div class="sub">全套仅 4 件 (~132g · 白件约1h10m打完)<br>摄像头支持 -25°~+15° 自由俯仰 · 屏幕：<b>{preset_name}</b></div>

  <div class="ctrl">
    <label><span>爆炸拆解视图 (Explode)</span><span id="exp-val">0%</span></label>
    <input id="explode" type="range" min="0" max="100" value="0" />
  </div>

  <div class="row">
    <button id="btn-xray">半透明透视内部</button>
    <button id="btn-ghost" class="active">显示硬件与-22°俯拍示意</button>
  </div>
  <div class="row">
    <button id="btn-front">正视图</button>
    <button id="btn-iso">轴测图</button>
    <button id="btn-top">俯视图(左声盘右控台)</button>
    <button id="btn-back">背视图(双线出口)</button>
  </div>

  <div class="legend">
    <div><span class="dot" style="background:#f1f5f9"></span>01 一体主箱体 + 02 声盘顶盖 (白色 PLA · 一盘快打)</div>
    <div><span class="dot" style="background:#1e293b;border:1px solid #64748b"></span>03 广角抽拉黑前脸 (黑色 PLA · 13分钟快打)</div>
    <div><span class="dot" style="background:#eab308"></span>04 滚花大旋钮帽 (丝绸银/金 PLA Silk · 10分钟)</div>
    <div><span class="dot" style="background:#38bdf8"></span>屋顶左区：圆形蓝牙音箱 (朝天无损发声 · 2秒拎起按底键)</div>
    <div><span class="dot" style="background:#ef4444"></span>红色摄像头：展示向桌面低头 -22° 俯拍无干涉姿态</div>
  </div>
</div>
<div id="canvas-wrap"></div>

<script type="importmap">
{{
  "imports": {{
    "three": "https://unpkg.com/three@0.162.0/build/three.module.js",
    "three/addons/": "https://unpkg.com/three@0.162.0/examples/jsm/"
  }}
}}
</script>
<script type="module">
import * as THREE from 'three';
import {{ OrbitControls }} from 'three/addons/controls/OrbitControls.js';

const PARTS = {data_json};
const wrap = document.getElementById('canvas-wrap');
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0f1217);

const camera = new THREE.PerspectiveCamera(40, window.innerWidth / window.innerHeight, 1, 2000);
camera.position.set(220, 210, 250);

const renderer = new THREE.WebGLRenderer({{ antialias: true }});
renderer.setPixelRatio(window.devicePixelRatio);
renderer.setSize(window.innerWidth, window.innerHeight);
wrap.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 78, 0);
controls.enableDamping = true;

scene.add(new THREE.AmbientLight(0xffffff, 0.72));
const dir1 = new THREE.DirectionalLight(0xffffff, 1.15);
dir1.position.set(180, 300, 220);
scene.add(dir1);
const dir2 = new THREE.DirectionalLight(0x93c5fd, 0.55);
dir2.position.set(-200, 120, -180);
scene.add(dir2);
scene.add(new THREE.GridHelper(320, 16, 0x334155, 0x1e293b));

const meshRecords = [];
for (const p of PARTS) {{
  const geo = new THREE.BufferGeometry();
  const raw = p.verts;
  const pos = new Float32Array(raw.length);
  for (let i = 0; i < raw.length; i += 3) {{
    pos[i]     =  raw[i];
    pos[i + 1] =  raw[i + 2];
    pos[i + 2] = -raw[i + 1];
  }}
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(p.faces);
  geo.computeVertexNormals();

  const mat = new THREE.MeshStandardMaterial({{
    color: p.color,
    roughness: p.name.includes('旋钮') ? 0.25 : 0.52,
    metalness: p.name.includes('旋钮') ? 0.65 : 0.06,
    transparent: p.opacity < 1.0,
    opacity: p.opacity,
    side: THREE.DoubleSide
  }});
  const mesh = new THREE.Mesh(geo, mat);
  scene.add(mesh);
  meshRecords.push({{ mesh, mat, cfg: p }});
}}

let xray = false;
let showGhost = true;
function updateTransforms() {{
  const exp = Number(document.getElementById('explode').value) / 100;
  document.getElementById('exp-val').textContent = Math.round(exp * 100) + '%';
  for (const r of meshRecords) {{
    r.mesh.position.y = r.cfg.explode_dz * exp;
    r.mesh.position.z = -r.cfg.explode_dy * exp;
    if (r.cfg.is_ghost) r.mesh.visible = showGhost;
    else {{
      r.mat.transparent = xray || r.cfg.opacity < 1.0;
      r.mat.opacity = xray ? 0.28 : r.cfg.opacity;
    }}
  }}
}}

document.getElementById('explode').addEventListener('input', updateTransforms);
document.getElementById('btn-xray').addEventListener('click', (e) => {{ xray = !xray; e.target.classList.toggle('active', xray); updateTransforms(); }});
document.getElementById('btn-ghost').addEventListener('click', (e) => {{ showGhost = !showGhost; e.target.classList.toggle('active', showGhost); updateTransforms(); }});
document.getElementById('btn-front').addEventListener('click', () => {{ camera.position.set(0, 85, 290); controls.target.set(0, 78, 0); }});
document.getElementById('btn-iso').addEventListener('click', () => {{ camera.position.set(220, 210, 250); controls.target.set(0, 78, 0); }});
document.getElementById('btn-top').addEventListener('click', () => {{ camera.position.set(0, 320, 40); controls.target.set(0, 78, 0); }});
document.getElementById('btn-back').addEventListener('click', () => {{ camera.position.set(0, 85, -290); controls.target.set(0, 78, 0); }});
window.addEventListener('resize', () => {{ camera.aspect = window.innerWidth / window.innerHeight; camera.updateProjectionMatrix(); renderer.setSize(window.innerWidth, window.innerHeight); }});
(function animate() {{ requestAnimationFrame(animate); controls.update(); renderer.render(scene, camera); }})();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")


# ==============================================================================
# 主流程：导出 4 件 STL + 多俯仰角 (-25°/0°/+15°) 全硬件零干涉校验
# ==============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="生成 SynapBox v3 一体坐顶极速版 STL 零件与预览")
    parser.add_argument("--screen", choices=list(SCREEN_PRESETS.keys()), default=CONFIG["SCREEN_PRESET"])
    parser.add_argument("--lens-offset-x", type=float, default=CONFIG["CAM_LENS_OFFSET_X"])
    args = parser.parse_args()

    cfg = dict(CONFIG)
    cfg["SCREEN_PRESET"] = args.screen
    cfg["CAM_LENS_OFFSET_X"] = args.lens_offset_x

    out_dir = Path(__file__).resolve().parent / "stl_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old_stl in out_dir.glob("*.stl"):
        old_stl.unlink()

    print(f"🚀 正在构建 SynapBox v3 一体坐顶极速版零件 (屏幕预设: {SCREEN_PRESETS[cfg['SCREEN_PRESET']]['name']})...")

    m_cab, cab_meta = build_01_unibody_cabinet(cfg)
    m_lid = build_02_top_deck_lid(cfg)
    m_face = build_03_front_faceplate(cfg, cab_meta)
    m_knob = build_04_control_knob(cfg)

    parts_to_save = [
        ("01_unibody_cabinet.stl", m_cab,  "白色基础 PLA · 一体主箱体 (单件备用)"),
        ("02_top_deck_lid.stl",    m_lid,  "白色基础 PLA · 左声盘右控台顶盖 (单件备用)"),
        ("03_front_faceplate.stl", m_face, "黑色基础 PLA · 广角抽拉前脸 (单件备用)"),
        ("04_control_knob.stl",    m_knob, "黑色基础 PLA · 滚花大旋钮 (单件备用)"),
    ]

    # 生成直接交给志愿者切片的「两盘合并版 STL」(间距 12mm，整体居中于热床原点，底面严格 Z=0)
    # 盘 1 (白色 PLA)：01 主箱体 (142×100) + 02 顶盖 (142×100) 沿 Y 并排，总占地 142×212mm
    m_plate_white = m_cab.translate((0.0, -56.0, 0.0)) + m_lid.translate((0.0, +56.0, 0.0))
    # 盘 2 (黑色 PLA)：03 前脸 (130×109.2) + 04 旋钮 (Ø30) 沿 X 并排并居中，总占地 172×109.2mm
    m_plate_black = m_face.translate((-21.0, 0.0, 0.0)) + m_knob.translate((+71.0, 0.0, 0.0))

    plates_to_save = [
        ("PLATE_1_WHITE_01_02.stl", m_plate_white, "【直接上机·白色PLA盘】含 01主箱体 + 02声盘顶盖"),
        ("PLATE_2_BLACK_03_04.stl", m_plate_black, "【直接上机·黑色PLA盘】含 03前脸面板 + 04大旋钮"),
    ]

    total_grams = 0.0
    white_grams = 0.0
    for fname, mf, note in parts_to_save + plates_to_save:
        tm = manifold_to_trimesh(mf)
        z_min = float(tm.bounds[0][2])
        assert abs(z_min) < 1e-4, f"{fname} 底面未贴合热床 Z=0 (z_min={z_min})!"
        assert tm.is_watertight, f"{fname} 非封闭水密流形!"
        if not fname.startswith("PLATE_"):
            n_comp = len(tm.split(only_watertight=False))
            assert n_comp == 1, f"{fname} 存在悬空分离块 (components={n_comp})!"
            # 严格校验不存在大面积水平悬空面 (fn.z < -0.78 且高度 Z > 0.3mm)
            fc = tm.triangles_center
            fn = tm.face_normals
            bad_overhang = (fc[:, 2] > 0.3) & (fn[:, 2] < -0.78)
            bad_area = float(tm.area_faces[bad_overhang].sum())
            assert bad_area < 500.0, f"{fname} 存在未支撑水平悬空面 ({bad_area:.1f} mm²)!"
        tm.export(str(out_dir / fname))
        ext = tm.extents
        est_grams = (tm.volume / 1000.0) * 0.42
        if not fname.startswith("PLATE_"):
            total_grams += est_grams
            if fname.startswith(("01_", "02_")):
                white_grams += est_grams
        print(
            f"  ✅ {fname:<25} | 尺寸: {ext[0]:5.1f}×{ext[1]:5.1f}×{ext[2]:5.1f} mm "
            f"| 水密: {str(tm.is_watertight):<5} | Z0平贴 | ~{est_grams:3.0f}g | {note}"
        )

    # 组装态坐标变换
    H = cfg["CABINET_H"]
    fp_center_z = cab_meta["fp_z0"] + cab_meta["fp_h"] / 2.0

    m_lid_asm = m_lid.translate((0.0, 0.0, H))
    m_face_asm = m_face.rotate((90.0, 0.0, 0.0)).translate((0.0, cab_meta["slot_y_center"] + 1.3, fp_center_z))
    m_knob_asm = m_knob.rotate((0.0, 180.0, 0.0)).translate((cfg["CTRL_X"], -21.0, H + 2.2 + 15.0))

    # 全套硬件实体构建 (含 -25° 大俯角 / 0° 平视 / +15° 仰拍 三种摄像头姿态！)
    ghost_spk = cyl_z(cfg["SPK_BOT_DIA"], cfg["SPK_H"], cfg["SPK_X"], cfg["SPK_Y"], H + 2.85, dia_top=cfg["SPK_TOP_DIA"])
    ghost_cam_0 = build_tilted_camera_ghost(cfg, cab_meta, 0.0)
    ghost_cam_down22 = build_tilted_camera_ghost(cfg, cab_meta, -22.0)
    ghost_cam_down25 = build_tilted_camera_ghost(cfg, cab_meta, -25.0)
    ghost_cam_up15 = build_tilted_camera_ghost(cfg, cab_meta, +15.0)

    preset = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]
    ghost_oled = m3d.Manifold()
    if preset["pcb_w"] > 0:
        bottom_zone_top = (cab_meta["cam_shelf_z"] - 2.0) - (cab_meta["fp_z0"] + cab_meta["fp_h"] / 2.0)
        bottom_zone_bot = -cab_meta["fp_h"] / 2.0 + 3.0
        scr_world_z = fp_center_z + (bottom_zone_top + bottom_zone_bot) / 2.0
        oled_y0 = cab_meta["slot_y_center"] + 1.35
        ghost_oled = (
            box_centered_xy(preset["pcb_w"], 1.8, preset["pcb_h"], 0.0, oled_y0 + 1.0, scr_world_z - preset["pcb_h"] / 2.0)
            + box_centered_xy(18.5, 22.0, 6.0, 0.0, oled_y0 + 13.0, scr_world_z + preset["pcb_h"] / 2.0 - 8.0)
        )

    ghost_bb170 = box_centered_xy(cfg["BB170_W"], cfg["BB170_D"], cfg["BB170_H"], -25.0, -5.0, 3.05)
    ghost_esp32 = (
        box_centered_xy(cfg["ESP32_W"], cfg["ESP32_D"], 14.0, -16.0, 31.5, 3.05)
        + box_centered_xy(26.0, 12.0, 8.0, 29.5, 31.5, 5.8)
    )
    # 位于右侧 X=+51.5 的 KY-040 编码器本体 (19×31×14mm 向下垂入右侧空旷区，完全避开中央 ±40.5mm 摄像头)
    ghost_encoder = box_centered_xy(19.0, 31.0, 14.0, cfg["CTRL_X"], -21.0, H - 14.2)

    printed_shell = m_cab + m_lid_asm + m_face_asm
    hw_checks = [
        ("屋顶圆形蓝牙音箱(Ø80.4→63.9×60.8)", ghost_spk),
        ("绿联摄像头 ·   0° 水平姿态",        ghost_cam_0),
        ("绿联摄像头 · -25° 大俯角拍桌面",    ghost_cam_down25),
        ("绿联摄像头 · +15° 仰角拍站姿评委",  ghost_cam_up15),
        ("2.42寸OLED+7针杜邦插头",            ghost_oled),
        ("170孔迷你面包板(47.5×35.5)",        ghost_bb170),
        ("ESP32-S3+右侧Type-C插头",           ghost_esp32),
        ("右侧KY-040旋转编码器模块",          ghost_encoder),
    ]
    print("\n🔍 自动化三维布尔零干涉校验 (含摄像头全俯仰行程):")
    for hw_name, hw_mf in hw_checks:
        if hw_mf.num_vert() == 0:
            continue
        inter_vol = (printed_shell ^ hw_mf).volume()
        status = "✅ 0.00 mm³ 零碰撞" if inter_vol < 1e-3 else f"❌ 警告: {inter_vol:.2f} mm³!"
        print(f"  • {hw_name:<32} -> {status}")
        assert inter_vol < 1e-3, f"硬件干涉: {hw_name} ({inter_vol:.2f} mm³)"

    # 同时校验编码器与摄像头在任意俯仰角下绝不互碰
    for cname, cmf in [("0°", ghost_cam_0), ("-25°", ghost_cam_down25), ("+15°", ghost_cam_up15)]:
        assert (ghost_encoder ^ cmf).volume() < 1e-3, f"编码器与摄像头({cname})碰撞!"

    for p_name, ma, mb in [("01_主箱 vs 02_顶盖", m_cab, m_lid_asm), ("01_主箱 vs 03_前脸", m_cab, m_face_asm)]:
        pv = (ma ^ mb).volume()
        assert pv < 1e-3, f"打印件干涉: {p_name} ({pv:.2f} mm³)"
    print(f"  • 全部装配与俯仰摆动校验         -> ✅ 100% 通过 (白色主件仅 ~{white_grams:.0f}g, 总重 ~{total_grams:.0f}g)")

    assembled_parts = [
        {"name": "01 一体主箱体",       "mesh": manifold_to_trimesh(m_cab),      "color": "#f1f5f9", "explode_dz": 0.0,   "explode_dy": 0.0},
        {"name": "02 左声盘右控台顶盖", "mesh": manifold_to_trimesh(m_lid_asm),  "color": "#f8fafc", "explode_dz": 78.0,  "explode_dy": 0.0},
        {"name": "03 广角一体黑前脸",   "mesh": manifold_to_trimesh(m_face_asm), "color": "#1e293b", "explode_dz": 25.0,  "explode_dy": -62.0},
        {"name": "04 丝绸滚花大旋钮",   "mesh": manifold_to_trimesh(m_knob_asm), "color": "#eab308", "explode_dz": 112.0, "explode_dy": 0.0},
        {"name": "圆形蓝牙音箱(坐顶)",  "mesh": manifold_to_trimesh(ghost_spk),  "color": "#38bdf8", "opacity": 0.78, "explode_dz": 125.0, "explode_dy": 0.0, "is_ghost": True},
        {"name": "摄像头(-22°俯拍姿态)","mesh": manifold_to_trimesh(ghost_cam_down22), "color": "#ef4444", "opacity": 0.62, "explode_dz": 28.0, "explode_dy": 0.0, "is_ghost": True},
        {"name": "170孔面包板",         "mesh": manifold_to_trimesh(ghost_bb170),"color": "#22c55e", "opacity": 0.70, "explode_dz": 12.0,  "explode_dy": 0.0, "is_ghost": True},
        {"name": "ESP32-S3+Type-C",     "mesh": manifold_to_trimesh(ghost_esp32),"color": "#a855f7", "opacity": 0.70, "explode_dz": 12.0,  "explode_dy": 0.0, "is_ghost": True},
        {"name": "KY-040编码器模块",    "mesh": manifold_to_trimesh(ghost_encoder),"color":"#f97316","opacity": 0.65, "explode_dz": 65.0,  "explode_dy": 0.0, "is_ghost": True},
    ]
    if ghost_oled.num_vert() > 0:
        assembled_parts.append({
            "name": "2.42寸OLED+7针杜邦头", "mesh": manifold_to_trimesh(ghost_oled), "color": "#10b981", "opacity": 0.65, "explode_dz": 25.0, "explode_dy": -40.0, "is_ghost": True
        })

    html_path = Path(__file__).resolve().parent / "preview_3d.html"
    export_interactive_html(assembled_parts, cfg, html_path)
    print(f"\n🎨 交互式 3D 预览已更新: {html_path}")


if __name__ == "__main__":
    main()
