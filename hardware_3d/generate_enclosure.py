#!/usr/bin/env python3
"""
SynapBox (灵犀声场) — 参数化 3D 打印外壳生成器 v2 (阶梯声学控制台版 · 适配拓竹 Bambu Lab H2D)
========================================================================================
专为实领硬件与顶置发声圆形蓝牙音箱定制：
1. 【前声场 · 100% 零遮挡】前部 sculpted 圆润声学托盘稳卡 Ø80.4→Ø63.9×60.8mm 顶部出声蓝牙音箱，
   底盘正中留 Ø52mm 倒角盲按大圆孔（侧面留充电线避让口），随手拎起或抬角盲按 1 秒开机，零拆机！
2. 【后暗仓 · 分离式敞口理线】音箱后方视觉盲区形成 116.4×70.4×60.8mm 敞口电控仓，内置独立的
   170 孔面包板 (47×35mm) 卡位 + ESP32-S3-N16R8 横向带插头通道 + 摄像头余线盘绕区与防拉扯柱，
   双手从正上方轻松插线，背后仅干净穿出 2 根 USB 线（无需 USB Hub）。
3. 【上感官塔 · 零干涉秒换前脸】默认适配实领 2.42 寸 7 针 SPI OLED 大屏 + 绿联 81×48×47mm 摄像头；
   摄像头 45° 免支撑托架后移避让，确保 2.42 寸大屏 PCB 与 7 针杜邦插头 100% 零碰撞。
4. 【顶盖细节优化】控制元件后置避开摄像头头体，编码器安装孔背面局部减薄至 2.0mm 确保 M7 螺母轻松锁紧。
5. 【全套 5 件 100% 平贴 Z=0 免支撑】直接拖入 Bambu Studio 关闭支撑即可高速开打！

用法：
  python generate_enclosure.py                  # 默认生成 2.42 寸 OLED 版全套 STL + 交互式 3D 预览网页
  python generate_enclosure.py --screen oled_154 # 若需切换其他屏幕尺寸可一键重出 04 黑色前脸
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh

# 高精度圆弧细分，确保 R16 大圆角、圆形声学底座与旋钮滚花打印出来丝滑无棱角
m3d.set_circular_segments(64)

# ==============================================================================
# 🔧 现场可一键微调的核心参数区 (单位：毫米 mm)
# ==============================================================================
CONFIG = {
    # 1. 整体阶梯控制台轮廓参数
    "OUTER_W": 122.0,          # 后立塔左右总宽 X
    "TOWER_D": 76.0,           # 后立塔前后总深 Y (纤薄紧凑，内净深 70.4mm)
    "BASE_H": 64.0,            # 下层电控暗仓高度 Z (与 3.2mm 底板 + 60.8mm 音箱顶面严格齐平！)
    "HEAD_H": 110.0,           # 上层感官立塔高度 Z
    "CORNER_R": 16.0,          # 立塔四周博朗风大圆角半径
    "WALL": 2.8,               # 主箱体壁厚
    "CLEARANCE": 0.35,         # 3D 打印装配公差 (适配拓竹 H2D 0.4mm 喷嘴)

    # 2. 顶部出声圆台蓝牙音箱参数 (实测：底 Ø80.4mm, 顶 Ø63.9mm, 高 60.8mm, 底部按键)
    "SPK_BOT_DIA": 80.4,       # 音箱底部圆直径
    "SPK_TOP_DIA": 63.9,       # 音箱顶部圆直径
    "SPK_H": 60.8,             # 音箱总高
    "SPK_RADIAL_CLR": 0.65,    # 音箱底座单边顺滑余量 (内径 Ø81.7mm，稳固不晃且单手 1 秒可拎起)
    "SPK_CRADLE_H": 15.2,      # 前声学托盘总高 (底板 3.2mm + 12.0mm 包覆深碗)
    "SPK_BTN_HOLE_DIA": 52.0,  # 底部直按开机键镂空大圆孔直径 (留 14.2mm 宽环形承重边)
    "SPK_CENTER_Y": -41.5,     # 音箱圆心相对立塔前脸 (Y=0) 的前移坐标

    # 3. 分离式电控仓硬件尺寸 (170孔面包板 + ESP32-S3 分开摆放)
    "BB170_W": 47.5,           # 170 孔迷你面包板长 (含公差预留至 50.0mm 卡槽)
    "BB170_D": 35.5,           # 170 孔迷你面包板宽 (含燕尾凸起预留至 38.0mm 卡槽)
    "BB170_H": 10.5,           # 面包板厚度
    "ESP32_W": 65.0,           # ESP32-S3-N16R8 核心板长 (横向平放，右侧留足 40mm 插 Type-C 头)
    "ESP32_D": 28.0,           # ESP32-S3-N16R8 核心板宽

    # 4. 自带 USB 免驱摄像头尺寸 (绿联 2K 含折叠夹实测 81 × 48 × 47 mm)
    "CAM_W": 81.0,             # 上部摄像头横条总宽
    "CAM_CLIP_W": 44.5,        # 下部折叠支架实宽
    "CAM_CLIP_H": 19.5,        # 下部折叠支架+转轴颈高
    "CAM_D": 48.0,             # 折叠支架前后深度
    "CAM_HEAD_D": 26.0,        # 上部镜头头体前后厚度 (后方留出近 40mm 竖井供顶盖编码器走线)
    "CAM_H": 47.0,             # 摄像头含支架总高
    "CAM_CLEARANCE": 1.2,      # 摄像头仓单边余量
    "CAM_LENS_OFFSET_X": 0.0,  # 镜头水平偏移
    "CAM_LENS_FROM_TOP": 13.8, # 镜头中心距顶边距离
    "CAM_DUAL_MIC_SPAN": 58.0, # 正面左右双降噪麦间距 (±29mm)
    "CAM_VISOR_W": 34.0,       # 跑道圆镜头视窗宽
    "CAM_VISOR_H": 22.0,       # 跑道圆镜头视窗高

    # 5. 屏幕预设型号 (默认已锁定实领的 2.42 寸 7 针 SPI OLED 大屏)
    "SCREEN_PRESET": "oled_242",

    # 6. 顶盖交互模块开孔参数 (已去掉超声波与独立声音传感器)
    "ENCODER_SHAFT_DIA": 7.5,  # KY-040 旋转编码器 M7 螺纹轴孔径
    "TOUCH_WIN_DIA": 12.0,     # KY-036 金属触摸模块触窗直径
    "LDR_PORT_DIA": 5.4,       # 光敏电阻模块采光孔径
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
    """生成中心在 (0, 0) 的圆角矩形二维截面"""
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
    """生成 XY 居中于 (x, y)、底面在 z0、高度为 h 的圆角柱体"""
    return rounded_rect_cs(w, d, r).extrude(h).translate((x, y, z0))


def box_centered_xy(w: float, d: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0) -> m3d.Manifold:
    """生成 XY 居中于 (x, y)、底面在 z0 的长方体"""
    return m3d.Manifold.cube((w, d, h), False).translate((x - w / 2, y - d / 2, z0))


def cyl_z(dia: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0, dia_top: float | None = None) -> m3d.Manifold:
    """生成沿 Z 轴、底面在 z0 的圆柱/圆台"""
    r1 = dia / 2.0
    r2 = r1 if dia_top is None else dia_top / 2.0
    return m3d.Manifold.cylinder(h, r1, r2, 64, False).translate((x, y, z0))


def cyl_y(dia: float, length: float, x: float = 0.0, y0: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +Y 方向延伸 (从 y0 到 y0+length)、中心在 (x, z) 的水平圆柱"""
    r = dia / 2.0
    return m3d.Manifold.cylinder(length, r, r, 64, False).rotate((-90.0, 0.0, 0.0)).translate((x, y0, z))


def cyl_x(dia: float, length: float, x0: float = 0.0, y: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +X 方向延伸 (从 x0 到 x0+length)、中心在 (y, z) 的水平圆柱"""
    r = dia / 2.0
    return m3d.Manifold.cylinder(length, r, r, 64, False).rotate((0.0, 90.0, 0.0)).translate((x0, y, z))


def stadium_slot_y(w: float, h: float, length: float, x: float = 0.0, y0: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +Y 方向贯穿的跑道圆孔"""
    r = min(w, h) / 2.0 - 0.05
    cs = rounded_rect_cs(w, h, r)
    return cs.extrude(length).rotate((-90.0, 0.0, 0.0)).translate((x, y0, z))


def stadium_slot_x(d_y: float, h_z: float, length_x: float, x0: float = 0.0, y: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +X 方向贯穿的跑道圆孔"""
    r = min(d_y, h_z) / 2.0 - 0.05
    cs = rounded_rect_cs(d_y, h_z, r)
    return cs.extrude(length_x).rotate((90.0, 0.0, 90.0)).translate((x0, y, z))


def manifold_to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh_data = m.to_mesh()
    verts = np.array(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.array(mesh_data.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=verts, faces=faces, process=False)


# ==============================================================================
# 各模块零件参数化构建器 (100% 平贴 Z=0 零支撑设计)
# ==============================================================================
def build_01_console_base(cfg: dict) -> m3d.Manifold:
    """
    Part 1: 阶梯声学托座与敞口电控底盘 (白色 PLA · 平贴 Z=0 免支撑)
    坐标系：后立塔占据 Y = [0, TOWER_D] (中心 Y_t = TOWER_D/2)，前圆台音箱圆心在 (0, SPK_CENTER_Y)
    """
    W = cfg["OUTER_W"]
    TD = cfg["TOWER_D"]
    BH = cfg["BASE_H"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    floor_h = 3.2
    yt_c = TD / 2.0

    spk_y = cfg["SPK_CENTER_Y"]
    cradle_h = cfg["SPK_CRADLE_H"]
    pocket_d = cfg["SPK_BOT_DIA"] + 2.0 * cfg["SPK_RADIAL_CLR"]  # Ø81.7 mm
    plinth_outer_d = pocket_d + 2.0 * 3.8                        # Ø89.3 mm 稳重圆润外沿

    # 1. 构建一体式阶梯外轮廓：后部立塔箱体 + 前部流线相切圆台声学底座
    tower_outer = rounded_box_z(W, TD, BH, R, 0.0, 0.0, yt_c)

    # 前部底座三维流线融合：将 Ø89.3mm 圆台底座 (顶边带 1.2mm 45° 倒角) 与后塔前部直接做三维凸包平滑相切！
    plinth_cyl_main = cyl_z(plinth_outer_d, cradle_h - 1.2, 0.0, spk_y, 0.0)
    plinth_cyl_top = cyl_z(plinth_outer_d, 1.2, 0.0, spk_y, cradle_h - 1.2, dia_top=plinth_outer_d - 2.4)
    plinth_rear_anchor = (
        rounded_box_z(W, 34.0, cradle_h - 1.2, R, 0.0, 0.0, 17.0)
        + rounded_box_z(W - 2.4, 34.0 - 2.4, 1.2, R - 1.2, cradle_h - 1.2, 0.0, 17.0)
    )
    plinth_outer = (plinth_cyl_main + plinth_cyl_top + plinth_rear_anchor).hull()

    body = tower_outer + plinth_outer

    # 2. 挖空后部敞口电控暗仓 (内净 116.4 × 70.4 × 60.8 mm，双手从上方无遮挡接线！)
    vault_cavity = rounded_box_z(W - 2 * wall, TD - 2 * wall, BH + 2.0, R - wall, floor_h, 0.0, yt_c)
    body = body - vault_cavity

    # 3. 挖空前部圆形蓝牙音箱专属卡槽 (圆柱内径 Ø81.7mm 确保 Ø80.4mm 大底顺滑放入，口部微扩导角)
    spk_pocket = cyl_z(pocket_d, cradle_h, 0.0, spk_y, floor_h)
    spk_entry_flare = cyl_z(pocket_d, 1.8, 0.0, spk_y, cradle_h - 1.6, dia_top=pocket_d + 2.4)
    # 底部正中央 Ø52mm 盲按开机大圆孔 + 上下双侧 45° 舒适指肚倒角
    btn_hole_d = cfg["SPK_BTN_HOLE_DIA"]
    btn_hole = cyl_z(btn_hole_d, floor_h + 2.0, 0.0, spk_y, -1.0)
    btn_bot_chamfer = cyl_z(btn_hole_d + 3.6, 1.8, 0.0, spk_y, -0.05, dia_top=btn_hole_d)
    # 前端底面隐形抬指凹槽 (宽 34mm × 深 10mm × 45° 坡顶，单指轻挑即可抬角盲按底键，零悬空！)
    front_lift_notch = (
        cyl_x(5.6, 34.0, -17.0, spk_y - plinth_outer_d / 2.0 + 3.0, 0.0)
    )
    # 右侧壁预留音箱充电线 U 型避让口 (宽 13mm，从口部向下开至 Z=4.2mm，边充边用也不挡线)
    spk_charge_slot = box_centered_xy(20.0, 13.0, cradle_h, pocket_d / 2.0 + 2.0, spk_y, floor_h + 1.0)

    body = body - spk_pocket - spk_entry_flare - btn_hole - btn_bot_chamfer - front_lift_notch - spk_charge_slot

    # 4. 敞口电控仓内部：分离式硬件限位浅槽 + 双防拉扯理线柱
    rib_h = 2.2
    rib_t = 1.8
    # (a) 前左区：170 孔迷你面包板 (47×35mm) 四角 L 型防滑定位框 (内净 50.0 × 37.6 mm，Y = [3.8, 41.4])
    bb_in_w, bb_in_d = 50.0, 37.6
    bb_cx, bb_cy = -27.5, 22.6
    bb_outer = box_centered_xy(bb_in_w + 2 * rib_t, bb_in_d + 2 * rib_t, rib_h, bb_cx, bb_cy, floor_h)
    bb_inner = box_centered_xy(bb_in_w, bb_in_d, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.2)
    bb_cross_gap = (
        box_centered_xy(bb_in_w - 14.0, bb_in_d + 2 * rib_t + 2.0, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.2)
        + box_centered_xy(bb_in_w + 2 * rib_t + 2.0, bb_in_d - 12.0, rib_h + 1.0, bb_cx, bb_cy, floor_h - 0.2)
    )
    bb_cradle = bb_outer - bb_inner - bb_cross_gap

    # (b) 后中左平直壁区：ESP32-S3-N16R8 横向平放限位挡条 (Y = [43.8, 72.4]，右侧留出 37mm 无遮挡插 Type-C 头！)
    esp_front_rib = box_centered_xy(60.0, rib_t, rib_h, -11.5, 42.5, floor_h)
    esp_left_stop = box_centered_xy(rib_t, 16.0, rib_h, -45.5, 58.0, floor_h)

    # (c) 前右盘线区：双 USB 线 (摄像头线 + ESP32 线) 防拉扯绕线柱 (Ø6.2 × 16mm，完全避开 Type-C 直插轴线)
    post_1 = cyl_z(6.2, 16.0, 24.0, 26.0, floor_h)
    post_2 = cyl_z(6.2, 16.0, 40.0, 26.0, floor_h)

    body = body + bb_cradle + esp_front_rib + esp_left_stop + post_1 + post_2

    # 5. 背部 (+Y = TD) 右侧底部双 USB 并排出线拱门 (宽 18mm × 高 12.5mm 跑道圆孔) + 左右两侧隐蔽散热竖槽
    rear_cable_exit = stadium_slot_y(18.0, 12.5, wall + 4.0, 36.0, TD - wall - 1.5, floor_h + 6.2)
    body = body - rear_cable_exit

    for sx in (-W / 2.0 - 1.5, W / 2.0 - wall - 1.5):
        for k in range(3):
            body = body - stadium_slot_x(3.0, 24.0, wall + 3.0, sx, 24.0 + k * 9.0, 34.0)

    # 6. 顶部 (Z = BH) 三向子母对位卡舌 (左、右、后三枚 3.5mm 高定位凸舌，底部通过 hull 生成 45° 内斜托，100% 零悬空！)
    tongue_t = 2.0
    tongue_h = 3.5
    inset = wall + clr  # 3.15 mm

    def make_corbel_tab_x(sign_x: float, y_center: float, length_y: float) -> m3d.Manifold:
        x_tab_center = sign_x * (W / 2.0 - inset - tongue_t / 2.0)
        x_wall_anchor = sign_x * (W / 2.0 - wall + 0.4)
        tongue = box_centered_xy(tongue_t, length_y, tongue_h + 0.4, x_tab_center, y_center, BH - 0.4)
        corbel = (
            box_centered_xy(0.8, length_y, 0.4, x_wall_anchor, y_center, BH - 3.2)
            + box_centered_xy(abs(x_wall_anchor - x_tab_center) + tongue_t, length_y, 0.4, (x_wall_anchor + x_tab_center) / 2.0, y_center, BH - 0.4)
        ).hull()
        return tongue + corbel

    tab_l = make_corbel_tab_x(-1.0, yt_c, 34.0)
    tab_r = make_corbel_tab_x(+1.0, yt_c, 34.0)

    y_tab_center = TD - inset - tongue_t / 2.0
    y_wall_anchor = TD - wall + 0.4
    tab_b = (
        box_centered_xy(48.0, tongue_t, tongue_h + 0.4, 0.0, y_tab_center, BH - 0.4)
        + (
            box_centered_xy(48.0, 0.8, 0.4, 0.0, y_wall_anchor, BH - 3.2)
            + box_centered_xy(48.0, abs(y_wall_anchor - y_tab_center) + tongue_t, 0.4, 0.0, (y_wall_anchor + y_tab_center) / 2.0, BH - 0.4)
        ).hull()
    )

    body = body + tab_l + tab_r + tab_b
    return body


def build_02_head_tower(cfg: dict) -> tuple[m3d.Manifold, dict]:
    """
    Part 2: 上层感官立塔 (白色 PLA · 平贴 Z=0 免支撑打印)
    局部坐标：中心在 (0, 0)，前脸为 -TD/2，后背为 +TD/2，底面平贴 Z=0
    内置：
      - 抽拉式前脸滑槽 (兼容 2.42 寸大 OLED PCB 及背部排针 100% 零干涉)
      - 后移式绿联摄像头 45° 免支撑双托架 + 上下双层防歪斜护翼
      - 底部三向子母对位盲槽 (45° 尖顶免桥接) + 超大中央过线口
    """
    W = cfg["OUTER_W"]
    D = cfg["TOWER_D"]
    H = cfg["HEAD_H"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    floor_h = 3.8

    outer = rounded_box_z(W, D, H, R, 0.0)
    cavity = rounded_box_z(W - 2 * wall, D - 2 * wall, H - floor_h + 1.0, R - wall, floor_h)

    # 1. 正面 (-Y) 抽拉前脸滑槽与可视大窗口 (直通顶部 H，零水平悬空！)
    fp_w = W - 2 * wall - 4.0                  # 112.4 mm
    fp_slot_w = fp_w + 2 * clr                 # 113.1 mm
    fp_slot_t = 2.6 + 2 * clr                  # 3.3 mm
    front_open_w = fp_w - 7.0                  # 105.4 mm
    slot_y_center = -D / 2.0 + wall + 1.8      # -33.4 mm

    front_cutout = box_centered_xy(front_open_w, wall + 8.0, H, 0.0, -D / 2.0 + wall / 2.0, floor_h + 2.8)
    rail_block_l = box_centered_xy(9.0, 7.5, H - floor_h, -(fp_slot_w / 2.0 + 1.0), -D / 2.0 + wall + 3.5, floor_h)
    rail_block_r = box_centered_xy(9.0, 7.5, H - floor_h, +(fp_slot_w / 2.0 + 1.0), -D / 2.0 + wall + 3.5, floor_h)
    rail_bottom = box_centered_xy(fp_slot_w + 8.0, 7.5, 2.8, 0.0, -D / 2.0 + wall + 3.5, floor_h)
    fp_groove = box_centered_xy(fp_slot_w, fp_slot_t, H + 5.0, 0.0, slot_y_center, floor_h + 1.2)

    # 2. 绿联摄像头 (81×48×47mm) 后移避让式 45° 免支撑托架
    # 关键设计：前脸背面在 Y = -31.75mm；将摄像头前表面设在 y_cam_front = -30.2mm，
    # 且承重斜托架从 y_shelf_start = -18.5mm 才开始向后延伸至 y_shelf_end = +18.5mm (长 37mm 稳托 48mm 折叠夹)！
    # 这样在 Y = [-31.75, -18.5] 的整整 13.2mm 景深内，全宽 110mm 完全畅通，2.42 寸大 OLED 滑入与排针 100% 零干涉！
    cam_w_clear = cfg["CAM_W"] + 2 * cfg["CAM_CLEARANCE"]          # 83.4 mm
    clip_w_clear = cfg["CAM_CLIP_W"] + 2 * cfg["CAM_CLEARANCE"]    # 46.9 mm
    cam_shelf_z = 57.0                                             # 下方留足 52mm 净高给 2.42 寸 OLED (PCB高 44.5mm)
    y_cam_front = slot_y_center + fp_slot_t / 2.0 + 1.5            # -30.25 mm
    y_cam_back = y_cam_front + cfg["CAM_D"] + 1.5                  # +19.25 mm
    y_shelf_start = -18.5
    shelf_len_y = y_cam_back - y_shelf_start                       # 37.75 mm

    inner_half_w = (W - 2 * wall) / 2.0                            # 58.2 mm
    ledge_x_inner = 12.5                                           # 中央留 25.0mm 宽通道供 7 针 OLED 杜邦头直通后仓！
    z_top = cam_shelf_z
    x_slope_root = min(inner_half_w, ledge_x_inner + (z_top - floor_h))  # 58.2 mm (刚好 45° 生根于底板与侧壁交角！)

    addons = rail_block_l + rail_block_r + rail_bottom
    for sign in (-1.0, +1.0):
        x_wall = sign * (inner_half_w + 1.5)
        x_root = sign * x_slope_root
        x_tip = sign * ledge_x_inner
        x_clip_stop = sign * (clip_w_clear / 2.0)   # ±23.45 mm 夹紧下部折叠底座
        x_head_stop = sign * (cam_w_clear / 2.0)    # ±41.70 mm 夹紧上部 81mm 摄像头头体

        # (a) 45° 免支撑承重主斜台 (位于 Y = [-18.5, +19.25])
        base_poly = [
            (x_wall, floor_h - 0.1),
            (x_root, floor_h - 0.1),
            (x_tip, z_top - 2.2),
            (x_tip, z_top),
            (x_wall, z_top),
        ]
        if sign > 0:
            base_poly = list(reversed(base_poly))
        shelf_main = (
            m3d.CrossSection([base_poly], m3d.FillRule.EvenOdd)
            .extrude(shelf_len_y)
            .rotate((90.0, 0.0, 0.0))
            .translate((0.0, y_shelf_start + shelf_len_y, 0.0))
        )

        # (b) 下层折叠底座左右限位台阶 (高 13mm)
        lower_guide = box_centered_xy(
            abs(x_wall - x_clip_stop),
            shelf_len_y,
            13.0,
            (x_wall + x_clip_stop) / 2.0,
            y_shelf_start + shelf_len_y / 2.0,
            z_top,
        )

        # (c) 上层 81mm 摄像头头体防歪斜限位护翼 (位于前部 Y = [-29.0, -6.0]，底带 45° 斜切生根于侧壁，零悬空！)
        head_guide_z0 = z_top + cfg["CAM_CLIP_H"] - 2.0  # 74.5 mm
        head_corbel_z0 = head_guide_z0 - abs(inner_half_w - abs(x_head_stop))  # 74.5 - 16.5 = 58.0 mm (> OLED 顶边！)
        head_poly = [
            (x_wall, head_corbel_z0),
            (x_head_stop, head_guide_z0),
            (x_head_stop, head_guide_z0 + 22.0),
            (x_wall, head_guide_z0 + 22.0),
        ]
        if sign > 0:
            head_poly = list(reversed(head_poly))
        upper_guide = (
            m3d.CrossSection([head_poly], m3d.FillRule.EvenOdd)
            .extrude(23.0)
            .rotate((90.0, 0.0, 0.0))
            .translate((0.0, -29.0 + 23.0, 0.0))
        )

        # (d) 托架末端后挡止退条 (卡住折叠底座尾部，中间避开摄像头尾线)
        rear_stop = box_centered_xy(
            abs(x_clip_stop - x_tip) + 8.0,
            4.0,
            10.5,
            sign * (ledge_x_inner + 8.0),
            y_cam_back + 2.0,
            z_top,
        )
        addons = addons + shelf_main + lower_guide + upper_guide + rear_stop

    clip_inner = rounded_box_z(W - 2.0, D - 2.0, H - 0.2, R - 1.0, floor_h - 0.2)
    head = (outer - cavity) + (addons ^ clip_inner) - front_cutout - fp_groove

    # 3. 底部中央超大过线通道 (宽 74mm × 深 36mm 圆角大孔，摄像头 USB-A 插头与全部杜邦线畅通无阻)
    wire_chute = rounded_box_z(74.0, 36.0, floor_h + 2.0, 8.0, -1.0, 0.0, 4.0)
    head = head - wire_chute

    # 4. 底部三向子母对位插槽 (在 Z=0 底板对应位置开 2.8mm 宽 × 4.0mm 深插槽，并在内壁加 45° 加强护套确保封闭不穿孔)
    slot_t = 2.0 + 2 * clr + 0.15  # 2.85 mm 槽宽 (滑配 2.0mm 凸舌)
    slot_d = 3.5 + 0.6             # 4.1 mm 槽深
    slot_inset_center = W / 2.0 - (wall + clr + 1.0)  # 距离中心 ±56.85 mm

    # 为防止 4.1mm 槽深穿透 3.8mm 底板形成悬空岛，先在槽位上方内壁补一圈带 45° 坡顶的内衬凸台 (高至 Z=7.5mm)
    boss_l = box_centered_xy(5.2, 38.0, 4.5, -slot_inset_center + 1.2, 0.0, floor_h - 0.2)
    boss_r = box_centered_xy(5.2, 38.0, 4.5, +slot_inset_center - 1.2, 0.0, floor_h - 0.2)
    boss_b = box_centered_xy(52.0, 5.2, 4.5, 0.0, D / 2.0 - (wall + clr + 1.0) - 1.2, floor_h - 0.2)
    head = head + ((boss_l + boss_r + boss_b) ^ rounded_box_z(W - 2.0, D - 2.0, 12.0, R - 1.0, 0.0))

    groove_l = box_centered_xy(slot_t, 35.2, slot_d + 0.5, -slot_inset_center, 0.0, -0.5)
    groove_r = box_centered_xy(slot_t, 35.2, slot_d + 0.5, +slot_inset_center, 0.0, -0.5)
    groove_b = box_centered_xy(49.2, slot_t, slot_d + 0.5, 0.0, D / 2.0 - (wall + clr + 1.0), -0.5)
    head = head - groove_l - groove_r - groove_b

    meta = {
        "fp_w": fp_w,
        "fp_h": H - floor_h - 4.7,      # 101.5 mm (顶盖裙边留足避让)
        "fp_z0": floor_h + 1.2,         # 5.0 mm
        "cam_shelf_z": cam_shelf_z,     # 57.0 mm
        "slot_y_center": slot_y_center, # -33.4 mm
        "y_cam_front": y_cam_front,     # -30.25 mm
    }
    return head, meta


def build_03_top_lid(cfg: dict) -> m3d.Manifold:
    """
    Part 3: 顶盖交互面板 (白色 PLA · 顶面朝下平贴 Z=0 倒置免支撑打印)
    关键工程细节：
      1. 全部 3 个模块 (旋钮编码器、金属触摸、光敏电阻) 布置在后半区 Y_local = +15..+19mm，
         组装后正处于摄像头头体后方的 39mm 空旷竖井正上方，杜邦排针垂直向下直通暗仓，绝不顶摄像头！
      2. 编码器安装位背面做 Ø22mm 沉孔局部减薄至 2.0mm 壁厚，确保 KY-040 短螺纹也能稳稳锁上 M7 螺母！
    """
    W = cfg["OUTER_W"]
    D = cfg["TOWER_D"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    lid_t = 3.2
    lip_h = 3.2

    top_plate = rounded_box_z(W, D, lid_t, R, 0.0)
    lip_outer = rounded_box_z(W - 2 * (wall + clr), D - 2 * (wall + clr), lip_h, R - wall - clr, lid_t)
    lip_inner = rounded_box_z(W - 2 * (wall + clr + 2.2), D - 2 * (wall + clr + 2.2), lip_h + 1.0, R - wall - clr - 2.2, lid_t - 0.2)
    # 前侧裙边留出抽拉前脸面板避让口
    front_relief = box_centered_xy(W, 12.0, lip_h + 1.0, 0.0, -D / 2.0 + wall + 4.0, lid_t - 0.1)

    lid = top_plate + (lip_outer - lip_inner - front_relief)

    # 倒置建模：绕 Y 轴翻转 180° 组装后 X 反号、Y 不变：
    # 组装后右侧 (+X = +33, Y = +15) 对应倒置时 x_inv = -33, y = +15 (旋转编码器)
    # 组装后左侧 (-X = -33, Y = +15) 对应倒置时 x_inv = +33, y = +15 (金属触摸)
    # 组装后后中 ( X =   0, Y = +18) 对应倒置时 x_inv =   0, y = +18 (光敏电阻)
    knob_x_inv = -33.0
    touch_x_inv = +33.0
    ctrl_y = +15.0
    ldr_y = +18.0

    # 1. KY-040 旋转编码器孔 (Ø7.5mm) + 背面 Ø22mm 沉台局部减薄至 2.0mm 厚度方便拧螺母
    encoder_hole = cyl_z(cfg["ENCODER_SHAFT_DIA"], lid_t + lip_h + 2.0, knob_x_inv, ctrl_y, -1.0)
    encoder_thin_pocket = cyl_z(22.0, lid_t + lip_h, knob_x_inv, ctrl_y, 2.0)
    lid = lid - encoder_hole - encoder_thin_pocket

    # 2. 金属触摸模块孔 (顶面 Z=0 微凹 Ø22mm 盲操触感环 + 中心 Ø12mm 触窗 + 背面定位浅环)
    tactile_dish = cyl_z(22.0, 0.6, touch_x_inv, ctrl_y, -0.05) - cyl_z(18.5, 0.7, touch_x_inv, ctrl_y, -0.1)
    touch_hole = cyl_z(cfg["TOUCH_WIN_DIA"], lid_t + lip_h + 2.0, touch_x_inv, ctrl_y, -1.0)
    touch_collar = cyl_z(17.6, 2.0, touch_x_inv, ctrl_y, lid_t) - cyl_z(14.0, 2.4, touch_x_inv, ctrl_y, lid_t - 0.1)
    lid = lid - tactile_dish - touch_hole + touch_collar

    # 3. 光敏电阻采光孔 (Ø5.4mm + 背面锥形聚光导套)
    ldr_hole = cyl_z(cfg["LDR_PORT_DIA"], lid_t + lip_h + 2.0, 0.0, ldr_y, -1.0)
    ldr_collar = cyl_z(10.0, 2.0, 0.0, ldr_y, lid_t) - cyl_z(6.2, 2.4, 0.0, ldr_y, lid_t - 0.1)
    lid = lid - ldr_hole + ldr_collar

    return lid


def build_04_front_faceplate(cfg: dict, head_meta: dict) -> m3d.Manifold:
    """
    Part 4: 一体黑可秒换抽拉前脸面板 (黑色 PLA · 正面朝下平贴 Z=0 打印，PEI 磨砂纹理朝外，~14 分钟快打)
    """
    fp_w = head_meta["fp_w"]
    fp_h = head_meta["fp_h"]
    fp_t = 2.6

    plate = box_centered_xy(fp_w, fp_h, fp_t, 0.0, 0.0, 0.0)

    # 1. 上半区：跑道圆摄像头镜头视窗 + 绿联自带左右双降噪麦克风拾音孔 (±29mm)
    lens_world_z = head_meta["cam_shelf_z"] + cfg["CAM_H"] - cfg["CAM_LENS_FROM_TOP"]
    fp_center_world_z = head_meta["fp_z0"] + fp_h / 2.0
    lens_local_y = lens_world_z - fp_center_world_z
    lens_local_x = cfg["CAM_LENS_OFFSET_X"]

    vw, vh = cfg["CAM_VISOR_W"], cfg["CAM_VISOR_H"]
    visor_hole = rounded_rect_cs(vw, vh, vh / 2.0 - 0.1).extrude(fp_t + 2.0).translate((lens_local_x, lens_local_y, -1.0))
    mic_span_half = cfg["CAM_DUAL_MIC_SPAN"] / 2.0
    mic_l = cyl_z(4.2, fp_t + 2.0, lens_local_x - mic_span_half, lens_local_y, -1.0)
    mic_r = cyl_z(4.2, fp_t + 2.0, lens_local_x + mic_span_half, lens_local_y, -1.0)
    plate = plate - visor_hole - mic_l - mic_r

    # 2. 下半区：2.42 寸 OLED 视窗 + 背面四角 L 型定位限位框 (上下正中留出 28mm 缺口避让 7 针排针焊点！)
    preset = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]
    if preset["win_w"] > 0 and preset["win_h"] > 0:
        bottom_zone_top = (head_meta["cam_shelf_z"] - 2.0) - fp_center_world_z
        bottom_zone_bot = -fp_h / 2.0 + 3.0
        scr_y = (bottom_zone_top + bottom_zone_bot) / 2.0
        scr_hole = rounded_rect_cs(preset["win_w"], preset["win_h"], 2.2).extrude(fp_t + 2.0).translate((0.0, scr_y, -1.0))
        plate = plate - scr_hole

        outer_frame = rounded_rect_cs(preset["pcb_w"] + 3.6, preset["pcb_h"] + 3.6, 2.0).extrude(2.2).translate((0.0, scr_y, fp_t))
        inner_frame = rounded_rect_cs(preset["pcb_w"] + 0.8, preset["pcb_h"] + 0.8, 1.0).extrude(2.6).translate((0.0, scr_y, fp_t - 0.1))
        # 上下长边中间开 28mm 宽避让口，兼容排针焊在上沿或下沿的任意 7 针 OLED 版本
        pin_relief = box_centered_xy(28.0, preset["pcb_h"] + 6.0, 2.8, 0.0, scr_y, fp_t - 0.1)
        plate = plate + (outer_frame - inner_frame - pin_relief)

    return plate


def build_05_control_knob(cfg: dict) -> m3d.Manifold:
    """
    Part 5: 博朗风 36 齿防滑滚花大旋钮帽 (Ø30×15mm，适配 6mm D 型/梅花轴)
    顶面朝下平贴 Z=0 倒置打印，100% 零支撑，建议用 PLA Silk 丝绸银/金打印 (~10 分钟)！
    """
    knob_d = 30.0
    knob_h = 15.0
    inv_body = cyl_z(knob_d - 2.4, 1.5, 0.0, 0.0, 0.0, dia_top=knob_d) + cyl_z(knob_d, knob_h - 1.5, 0.0, 0.0, 1.5)
    for i in range(36):
        ang = 2 * math.pi * i / 36
        gx = (knob_d / 2.0) * math.cos(ang)
        gy = (knob_d / 2.0) * math.sin(ang)
        inv_body = inv_body - cyl_z(1.3, knob_h - 2.2, gx, gy, 1.6)
    # 顶面 (Z=0) 博朗刻度槽
    inv_body = inv_body - box_centered_xy(2.0, 9.0, 0.8, 0.0, -knob_d / 2.0 + 6.5, -0.05)
    # 朝上 (+Z) 减重腔与 Ø6.25mm D 型轴套
    skirt_cut = cyl_z(knob_d - 5.6, knob_h - 4.0, 0.0, 0.0, 4.5) - cyl_z(11.6, knob_h, 0.0, 0.0, 0.0)
    shaft_hole = cyl_z(6.25, knob_h - 2.5, 0.0, 0.0, 3.0)
    d_flat = box_centered_xy(7.0, 2.0, knob_h - 2.5, 0.0, 6.25 / 2.0 - 0.55, 3.0)
    return inv_body - skirt_cut - (shaft_hole - d_flat)


# ==============================================================================
# 生成独立可离线交互的 Three.js 3D 装配与爆炸视图预览器 (preview_3d.html)
# ==============================================================================
def export_interactive_html(assembled_parts: list[dict], cfg: dict, out_html: Path) -> None:
    """将真实 STL 网格与全套内部硬件占位块嵌入单个 HTML，支持旋转/爆炸拆解/半透明透视检查"""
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
<title>SynapBox v2 阶梯声学控制台 · 3D 打印结构预览器</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0f1217; color: #eceff4; font-family: system-ui, -apple-system, sans-serif; overflow: hidden; }}
  #canvas-wrap {{ width: 100vw; height: 100vh; }}
  .panel {{
    position: fixed; top: 20px; left: 20px; width: 336px;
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
  <h1>SynapBox v2 · 阶梯声学控制台</h1>
  <div class="sub">前圆台蓝牙音箱(Ø80.4→63.9×60.8) + 后分离式电控塔<br>总尺寸 122×162×177mm · 屏幕：<b>{preset_name}</b></div>

  <div class="ctrl">
    <label><span>爆炸拆解视图 (Explode)</span><span id="exp-val">0%</span></label>
    <input id="explode" type="range" min="0" max="100" value="0" />
  </div>

  <div class="row">
    <button id="btn-xray">半透明透视暗仓</button>
    <button id="btn-ghost" class="active">显示内部硬件</button>
  </div>
  <div class="row">
    <button id="btn-front">正视图</button>
    <button id="btn-iso">轴测图</button>
    <button id="btn-bottom">仰视图(Ø52底孔)</button>
    <button id="btn-back">背视图(双线出口)</button>
  </div>

  <div class="legend">
    <div><span class="dot" style="background:#f1f5f9"></span>01 阶梯底盘 + 02 上层感官塔 + 03 顶盖 (白色 PLA)</div>
    <div><span class="dot" style="background:#1e293b;border:1px solid #64748b"></span>04 抽拉式一体黑前脸面板 (黑色 PLA · 14分钟快打)</div>
    <div><span class="dot" style="background:#eab308"></span>05 滚花大旋钮帽 (丝绸银/金 PLA Silk · 10分钟)</div>
    <div><span class="dot" style="background:#38bdf8"></span>青色圆台：顶部出声蓝牙音箱 (底按键可从底孔直按)</div>
    <div><span class="dot" style="background:#ef4444"></span>红色/绿色块：摄像头 + 2.42"OLED + ESP32 + 170面包板</div>
    <div style="margin-top:6px;color:#64748b">鼠标左键旋转 · 滚轮缩放 · 右键平移</div>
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
camera.position.set(240, 200, 270);

const renderer = new THREE.WebGLRenderer({{ antialias: true }});
renderer.setPixelRatio(window.devicePixelRatio);
renderer.setSize(window.innerWidth, window.innerHeight);
wrap.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 82, 5);
controls.enableDamping = true;

scene.add(new THREE.AmbientLight(0xffffff, 0.72));
const dir1 = new THREE.DirectionalLight(0xffffff, 1.15);
dir1.position.set(180, 300, 220);
scene.add(dir1);
const dir2 = new THREE.DirectionalLight(0x93c5fd, 0.55);
dir2.position.set(-200, 120, -180);
scene.add(dir2);

const grid = new THREE.GridHelper(320, 16, 0x334155, 0x1e293b);
scene.add(grid);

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
    if (r.cfg.is_ghost) {{
      r.mesh.visible = showGhost;
    }} else {{
      r.mat.transparent = xray || r.cfg.opacity < 1.0;
      r.mat.opacity = xray ? 0.28 : r.cfg.opacity;
    }}
  }}
}}

document.getElementById('explode').addEventListener('input', updateTransforms);
document.getElementById('btn-xray').addEventListener('click', (e) => {{
  xray = !xray;
  e.target.classList.toggle('active', xray);
  updateTransforms();
}});
document.getElementById('btn-ghost').addEventListener('click', (e) => {{
  showGhost = !showGhost;
  e.target.classList.toggle('active', showGhost);
  updateTransforms();
}});
document.getElementById('btn-front').addEventListener('click', () => {{
  camera.position.set(0, 95, 330); controls.target.set(0, 82, 0);
}});
document.getElementById('btn-iso').addEventListener('click', () => {{
  camera.position.set(240, 200, 270); controls.target.set(0, 82, 5);
}});
document.getElementById('btn-bottom').addEventListener('click', () => {{
  camera.position.set(0, -240, 80); controls.target.set(0, 20, 15);
}});
document.getElementById('btn-back').addEventListener('click', () => {{
  camera.position.set(0, 95, -320); controls.target.set(0, 82, -20);
}});

window.addEventListener('resize', () => {{
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
}});

function animate() {{
  requestAnimationFrame(animate);
  controls.update();
  renderer.render(scene, camera);
}}
animate();
</script>
</body>
</html>
"""
    out_html.write_text(html, encoding="utf-8")


# ==============================================================================
# 主流程：生成 STL + 自动布尔碰撞/水密性校验 + 导出交互式 HTML 预览
# ==============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="生成 SynapBox v2 阶梯声学控制台 STL 零件与 3D 预览")
    parser.add_argument("--screen", choices=list(SCREEN_PRESETS.keys()), default=CONFIG["SCREEN_PRESET"],
                        help="选择前脸面板屏幕开孔尺寸预设")
    parser.add_argument("--lens-offset-x", type=float, default=CONFIG["CAM_LENS_OFFSET_X"],
                        help="摄像头镜头水平偏移量 mm")
    args = parser.parse_args()

    cfg = dict(CONFIG)
    cfg["SCREEN_PRESET"] = args.screen
    cfg["CAM_LENS_OFFSET_X"] = args.lens_offset_x

    out_dir = Path(__file__).resolve().parent / "stl_output"
    out_dir.mkdir(parents=True, exist_ok=True)
    # 清理旧版遗留 STL，防止现场打印误拖入旧文件
    for old_stl in out_dir.glob("*.stl"):
        old_stl.unlink()

    print(f"🚀 正在构建 SynapBox v2 阶梯声学控制台零件 (屏幕预设: {SCREEN_PRESETS[cfg['SCREEN_PRESET']]['name']})...")

    m_base = build_01_console_base(cfg)
    m_head, head_meta = build_02_head_tower(cfg)
    m_lid = build_03_top_lid(cfg)
    m_face = build_04_front_faceplate(cfg, head_meta)
    m_knob = build_05_control_knob(cfg)

    parts_to_save = [
        ("01_console_base.stl",     m_base, "白色基础 PLA · 声学圆台座+敞口电控暗仓"),
        ("02_head_tower.stl",       m_head, "白色基础 PLA · 上层摄像头与屏幕立塔"),
        ("03_top_lid.stl",          m_lid,  "白色基础 PLA · 倒置平放免支撑顶盖"),
        ("04_front_faceplate.stl",  m_face, "黑色基础 PLA · 顶面朝下 14 分钟快打前脸"),
        ("05_control_knob.stl",     m_knob, "丝绸银/金 PLA Silk · 滚花大旋钮 (~10min)"),
    ]

    total_grams = 0.0
    for fname, mf, note in parts_to_save:
        tm = manifold_to_trimesh(mf)
        z_min = float(tm.bounds[0][2])
        assert abs(z_min) < 1e-4, f"{fname} 底面未贴合热床 Z=0 (z_min={z_min})!"
        assert tm.is_watertight, f"{fname} 非封闭水密流形!"
        fpath = out_dir / fname
        tm.export(str(fpath))
        ext = tm.extents
        vol_cm3 = tm.volume / 1000.0
        est_grams = vol_cm3 * 0.42
        total_grams += est_grams
        print(
            f"  ✅ {fname:<25} | 尺寸: {ext[0]:5.1f}×{ext[1]:5.1f}×{ext[2]:5.1f} mm "
            f"| 封闭水密: {str(tm.is_watertight):<5} | Z0平贴 | ~{est_grams:3.0f}g | {note}"
        )

    # ==========================================================================
    # 组装态空间变换与全套真实硬件三维布尔零干涉验证
    # ==========================================================================
    yt_c = cfg["TOWER_D"] / 2.0
    z_head = cfg["BASE_H"]
    fp_center_z = z_head + head_meta["fp_z0"] + head_meta["fp_h"] / 2.0

    m_head_asm = m_head.translate((0.0, yt_c, z_head))
    m_face_asm = (
        m_face
        .rotate((90.0, 0.0, 0.0))
        .translate((0.0, yt_c + head_meta["slot_y_center"] + 1.3, fp_center_z))
    )
    m_lid_asm = (
        m_lid
        .rotate((0.0, 180.0, 0.0))
        .translate((0.0, yt_c, z_head + cfg["HEAD_H"] + 3.2))
    )
    m_knob_asm = (
        m_knob
        .rotate((0.0, 180.0, 0.0))
        .translate((33.0, yt_c + 15.0, z_head + cfg["HEAD_H"] + 3.2 + 15.5))
    )

    # 构建全套内部真实硬件三维实体 (用于预览与严格布尔干涉检测)
    # 1) 顶部出声圆台蓝牙音箱 (底 Ø80.4 -> 顶 Ø63.9 × 高 60.8mm，底面放在 Z=3.22mm)
    ghost_spk = cyl_z(cfg["SPK_BOT_DIA"], cfg["SPK_H"], 0.0, cfg["SPK_CENTER_Y"], 3.22, dia_top=cfg["SPK_TOP_DIA"])

    # 2) 绿联摄像头 L 型真实轮廓 (下部 44.5×48×19.5mm 折叠夹 + 上部 81×26×27.5mm 镜头横条)
    cam_y0 = yt_c + head_meta["y_cam_front"] + 0.5
    cam_z0 = z_head + head_meta["cam_shelf_z"] + 0.05
    ghost_cam_clip = box_centered_xy(cfg["CAM_CLIP_W"], cfg["CAM_D"], cfg["CAM_CLIP_H"], 0.0, cam_y0 + cfg["CAM_D"] / 2.0, cam_z0)
    ghost_cam_head = box_centered_xy(cfg["CAM_W"], cfg["CAM_HEAD_D"], cfg["CAM_H"] - cfg["CAM_CLIP_H"], 0.0, cam_y0 + cfg["CAM_HEAD_D"] / 2.0, cam_z0 + cfg["CAM_CLIP_H"])
    ghost_cam = ghost_cam_clip + ghost_cam_head

    # 3) 2.42 寸 OLED PCB + 背部 7 针 SPI 杜邦母头插头 (深 22mm)
    preset = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]
    ghost_oled = m3d.Manifold()
    if preset["pcb_w"] > 0:
        bottom_zone_top = (head_meta["cam_shelf_z"] - 2.0) - (head_meta["fp_z0"] + head_meta["fp_h"] / 2.0)
        bottom_zone_bot = -head_meta["fp_h"] / 2.0 + 3.0
        scr_world_z = fp_center_z + (bottom_zone_top + bottom_zone_bot) / 2.0
        oled_y0 = yt_c + head_meta["slot_y_center"] + 1.35
        ghost_oled_pcb = box_centered_xy(preset["pcb_w"], 1.8, preset["pcb_h"], 0.0, oled_y0 + 1.0, scr_world_z - preset["pcb_h"] / 2.0)
        ghost_oled_pins = box_centered_xy(18.5, 22.0, 6.0, 0.0, oled_y0 + 13.0, scr_world_z + preset["pcb_h"] / 2.0 - 8.0)
        ghost_oled = ghost_oled_pcb + ghost_oled_pins

    # 4) 170 孔迷你面包板 (47.5 × 35.5 × 10.5 mm) + ESP32-S3-N16R8 (65 × 28 × 14 mm 含 26mm 长直插 Type-C 插头)
    ghost_bb170 = box_centered_xy(cfg["BB170_W"], cfg["BB170_D"], cfg["BB170_H"], -27.5, 22.6, 3.25)
    ghost_esp32 = (
        box_centered_xy(cfg["ESP32_W"], cfg["ESP32_D"], 14.0, -11.5, 58.2, 3.25)
        + box_centered_xy(26.0, 12.0, 8.0, 34.0, 58.2, 6.0)  # 右端直插的 26mm 长 Type-C 插头示意
    )

    # 5) 顶盖下方 KY-040 旋转编码器模块本体 (31 × 19 × 14 mm 向下伸入后部竖井)
    ghost_encoder = box_centered_xy(19.0, 31.0, 14.0, 33.0, yt_c + 15.0, z_head + cfg["HEAD_H"] - 14.2)

    # 执行自动化 CSG 零干涉碰撞检查
    printed_shell = m_base + m_head_asm + m_face_asm + m_lid_asm
    hw_checks = [
        ("圆台蓝牙音箱(Ø80.4→63.9×60.8)", ghost_spk),
        ("绿联摄像头(81×48×47 L型)",      ghost_cam),
        ("2.42寸OLED+7针杜邦插头",        ghost_oled),
        ("170孔迷你面包板(47.5×35.5)",    ghost_bb170),
        ("ESP32-S3+Type-C插头",           ghost_esp32),
        ("顶盖下方KY-040编码器模块",       ghost_encoder),
    ]
    print("\n🔍 自动化三维布尔干涉校验 (CSG Intersection Volume Check):")
    for hw_name, hw_mf in hw_checks:
        if hw_mf.num_vert() == 0:
            continue
        inter_vol = (printed_shell ^ hw_mf).volume()
        status = "✅ 0.00 mm³ 零碰撞" if inter_vol < 1e-3 else f"❌ 警告: 干涉体积 {inter_vol:.2f} mm³!"
        print(f"  • {hw_name:<30} -> {status}")
        assert inter_vol < 1e-3, f"检测到硬件干涉: {hw_name} ({inter_vol:.2f} mm³)"

    pair_checks = [
        ("01_底座 vs 02_立塔", m_base, m_head_asm),
        ("02_立塔 vs 04_前脸", m_head_asm, m_face_asm),
        ("02_立塔 vs 03_顶盖", m_head_asm, m_lid_asm),
    ]
    for p_name, ma, mb in pair_checks:
        pv = (ma ^ mb).volume()
        assert pv < 1e-3, f"打印件装配干涉: {p_name} ({pv:.2f} mm³)"
    print(f"  • 打印件两两装配公差校验         -> ✅ 全部通过 (预估总耗材 ~{total_grams:.0f}g)")

    assembled_parts = [
        {"name": "01 阶梯声学与电控底盘", "mesh": manifold_to_trimesh(m_base),     "color": "#f1f5f9", "explode_dz": 0.0,   "explode_dy": 0.0},
        {"name": "02 上层感官立塔",       "mesh": manifold_to_trimesh(m_head_asm), "color": "#f8fafc", "explode_dz": 72.0,  "explode_dy": 0.0},
        {"name": "03 顶盖交互面板",       "mesh": manifold_to_trimesh(m_lid_asm),  "color": "#f1f5f9", "explode_dz": 135.0, "explode_dy": 0.0},
        {"name": "04 抽拉一体黑前脸",     "mesh": manifold_to_trimesh(m_face_asm), "color": "#1e293b", "explode_dz": 72.0,  "explode_dy": -60.0},
        {"name": "05 丝绸滚花大旋钮",     "mesh": manifold_to_trimesh(m_knob_asm), "color": "#eab308", "explode_dz": 165.0, "explode_dy": 0.0},
        {"name": "蓝牙音箱(Ø80.4→63.9×60.8)", "mesh": manifold_to_trimesh(ghost_spk), "color": "#38bdf8", "opacity": 0.72, "explode_dz": 38.0, "explode_dy": -25.0, "is_ghost": True},
        {"name": "绿联摄像头(81×48×47)",      "mesh": manifold_to_trimesh(ghost_cam), "color": "#ef4444", "opacity": 0.55, "explode_dz": 72.0, "explode_dy": 0.0,   "is_ghost": True},
        {"name": "170孔面包板(47×35)",        "mesh": manifold_to_trimesh(ghost_bb170),"color": "#22c55e","opacity": 0.65, "explode_dz": 22.0, "explode_dy": 0.0,   "is_ghost": True},
        {"name": "ESP32-S3+Type-C插头",       "mesh": manifold_to_trimesh(ghost_esp32),"color": "#a855f7","opacity": 0.65, "explode_dz": 22.0, "explode_dy": 0.0,   "is_ghost": True},
        {"name": "KY-040编码器模块",          "mesh": manifold_to_trimesh(ghost_encoder),"color":"#f97316","opacity": 0.60, "explode_dz": 122.0,"explode_dy": 0.0,   "is_ghost": True},
    ]
    if ghost_oled.num_vert() > 0:
        assembled_parts.append({
            "name": "2.42寸OLED+7针杜邦头", "mesh": manifold_to_trimesh(ghost_oled), "color": "#10b981", "opacity": 0.60, "explode_dz": 72.0, "explode_dy": -40.0, "is_ghost": True
        })

    html_path = Path(__file__).resolve().parent / "preview_3d.html"
    export_interactive_html(assembled_parts, cfg, html_path)
    print(f"\n🎨 交互式 3D 装配与爆炸预览已更新: {html_path}")


if __name__ == "__main__":
    main()
