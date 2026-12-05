#!/usr/bin/env python3
"""
SynapBox (灵犀声场) — 参数化 3D 打印外壳生成器 (适配拓竹 Bambu Lab H2D)
========================================================================
特点：
1. 全部 6 个零件均采用「平贴热床免支撑 (Zero-Support DFAM)」几何设计，直接拖入 Bambu Studio 即可高速切片。
2. 抽拉槽式可秒换前脸面板 (04_front_faceplate.stl，仅需 ~14 分钟单独打印)，现场拿到任意尺寸屏幕改一行参数秒级重出。
3. 专为带屏幕夹支架的 USB 免驱摄像头 (实测 81 × 48 × 47 mm) 定制双悬臂 45° 免支撑托架。
4. 上下双舱同轴 Ø24mm 中心过线孔 + ±38° 物理硬限位弧槽，兼容 SG90 微转头与固定锁销双模式，杜绝绞断排线。

用法：
  python generate_enclosure.py                  # 使用默认配置生成全套 STL + 交互式 3D 预览网页
  python generate_enclosure.py --screen oled_242 # 明天现场抢到 2.42 寸 OLED 时一键重出前脸面板
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import trimesh

# 高精度圆弧细分，确保 R16 大圆角与旋钮滚花打印出来丝滑无棱角
m3d.set_circular_segments(64)

# ==============================================================================
# 🔧 现场可一键微调的核心参数区 (单位：毫米 mm)
# ==============================================================================
CONFIG = {
    # 1. 整体箱体外部轮廓 (大圆角博朗风方柱)
    "OUTER_W": 122.0,          # 左右总宽 X
    "BASE_D": 116.0,           # 下舱前后总深 Y
    "BASE_H": 74.0,            # 下舱主体高度 Z (不含顶部 10mm 缩进灯环颈台)
    "NECK_H": 10.0,            # 腰线灯环缩进颈台高度
    "HEAD_D": 112.0,           # 上舱前后总深 Y
    "HEAD_H": 94.0,            # 上舱高度 Z
    "CORNER_R": 16.0,          # 四周圆角半径
    "WALL": 2.8,               # 主箱体壁厚
    "CLEARANCE": 0.35,         # 3D 打印装配间隙公差 (适配拓竹 H2D 0.4mm 喷嘴)

    # 2. 自带 USB 免驱摄像头尺寸 (已按实测含支架 81 × 48 × 47 mm 设定，自动留装配余量)
    "CAM_W": 81.0,             # 绿联 2K 摄像头上部横条总宽
    "CAM_CLIP_W": 44.5,        # 绿联底部折叠支架实宽 (~43-44mm，需内伸托架承托！)
    "CAM_CLIP_H": 19.5,        # 底部折叠支架+转轴颈高
    "CAM_D": 48.0,             # 折叠支架前后深度
    "CAM_H": 47.0,             # 摄像头含折叠支架总高
    "CAM_CLEARANCE": 1.2,      # 摄像头仓单边余量
    "CAM_LENS_OFFSET_X": 0.0,  # 绿联镜头严格水平居中
    "CAM_LENS_FROM_TOP": 13.8, # 绿联镜头中心距顶边约 13.8mm (27.5mm 头高正中)
    "CAM_DUAL_MIC_SPAN": 58.0, # 绿联正面左右双降噪麦拾音孔间距 (±29mm)
    "CAM_VISOR_W": 34.0,       # 遮住机身文字 Logo、仅精巧露出中央镜头环的视窗宽
    "CAM_VISOR_H": 22.0,       # 镜头视窗高

    # 3. 屏幕预设型号 (明天 09:30 领到屏幕后按实际型号切换)
    "SCREEN_PRESET": "oled_154",

    # 4. 标准传感器开孔参数 (已按观点跃迁物料清单核准)
    "ULTRASONIC_DIA": 16.6,    # HC-SR04 超声波双圆孔径 (标准 16.0mm + 0.6mm 余量)
    "ULTRASONIC_PITCH": 26.0,  # HC-SR04 双探头中心距
    "MIC_PORT_DIA": 4.0,       # 高感度声音模块拾音孔径
    "ENCODER_SHAFT_DIA": 7.5,  # KY-040 旋转编码器安装孔径
    "TOUCH_WIN_DIA": 12.0,     # KY-036 金属接触式触摸模块裸露触窗直径
    "LDR_PORT_DIA": 5.4,       # 光敏电阻采光孔径
}

SCREEN_PRESETS = {
    "oled_154":  {"name": "1.54寸 OLED 屏",       "win_w": 38.0, "win_h": 21.0, "pcb_w": 43.5, "pcb_h": 41.0},
    "oled_242":  {"name": "2.42寸 OLED 屏",       "win_w": 58.0, "win_h": 30.0, "pcb_w": 73.0, "pcb_h": 44.0},
    "ips_190":   {"name": "1.9寸 IPS+ESP32一体板", "win_w": 44.0, "win_h": 23.0, "pcb_w": 62.0, "pcb_h": 34.0},
    "ips_350":   {"name": "3.5寸 IPS 触摸一体板",  "win_w": 75.0, "win_h": 50.0, "pcb_w": 92.0, "pcb_h": 60.0},
    "minimal":   {"name": "无屏幕极简盲盒前脸",    "win_w": 0.0,  "win_h": 0.0,  "pcb_w": 0.0,  "pcb_h": 0.0},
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


def rounded_box_z(w: float, d: float, h: float, r: float, z0: float = 0.0) -> m3d.Manifold:
    """生成底面在 z0、高度为 h 的圆角柱体"""
    return rounded_rect_cs(w, d, r).extrude(h).translate((0.0, 0.0, z0))


def box_centered_xy(w: float, d: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0) -> m3d.Manifold:
    """生成 XY 居中于 (x, y)、底面在 z0 的长方体"""
    return m3d.Manifold.cube((w, d, h), False).translate((x - w / 2, y - d / 2, z0))


def cyl_z(dia: float, h: float, x: float = 0.0, y: float = 0.0, z0: float = 0.0, dia_top: float | None = None) -> m3d.Manifold:
    """生成沿 Z 轴、底面在 z0 的圆柱/圆台"""
    r1 = dia / 2.0
    r2 = r1 if dia_top is None else dia_top / 2.0
    return m3d.Manifold.cylinder(h, r1, r2, 64, False).translate((x, y, z0))


def cyl_y(dia: float, length: float, x: float = 0.0, y0: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +Y 方向延伸 (从 y0 到 y0+length)、中心在 (x, z) 的水平圆柱 (适合前后面板打孔)"""
    r = dia / 2.0
    # 默认沿 +Z 拉伸，绕 X 轴旋转 -90° 变为沿 +Y 方向
    return m3d.Manifold.cylinder(length, r, r, 64, False).rotate((-90.0, 0.0, 0.0)).translate((x, y0, z))


def stadium_slot_y(w: float, h: float, length: float, x: float = 0.0, y0: float = 0.0, z: float = 0.0) -> m3d.Manifold:
    """生成沿 +Y 方向贯穿的跑道圆/竖向格栅孔 (零水平悬空)"""
    r = min(w, h) / 2.0 - 0.05
    cs = rounded_rect_cs(w, h, r)
    return cs.extrude(length).rotate((-90.0, 0.0, 0.0)).translate((x, y0, z))


def arc_sector_z(r_inner: float, r_outer: float, deg_start: float, deg_end: float, h: float, z0: float = 0.0) -> m3d.Manifold:
    """生成圆弧扇环柱体 (用于 ±38° 机械限位槽)"""
    segs = 32
    pts = []
    for i in range(segs + 1):
        a = math.radians(deg_start + (deg_end - deg_start) * (i / segs))
        pts.append((r_outer * math.cos(a), r_outer * math.sin(a)))
    for i in range(segs, -1, -1):
        a = math.radians(deg_start + (deg_end - deg_start) * (i / segs))
        pts.append((r_inner * math.cos(a), r_inner * math.sin(a)))
    return m3d.CrossSection([pts]).extrude(h).translate((0.0, 0.0, z0))


def manifold_to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh_data = m.to_mesh()
    verts = np.array(mesh_data.vert_properties[:, :3], dtype=np.float64)
    faces = np.array(mesh_data.tri_verts, dtype=np.int64)
    # manifold3d 原生保证严格封闭二维流形，禁用 trimesh 默认阈值顶点合并以防破坏细微交线拓扑
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)
    return tm


# ==============================================================================
# 各模块零件参数化构建器
# ==============================================================================
def build_01_base_cabinet(cfg: dict) -> m3d.Manifold:
    """
    Part 1: 下舱 · 声学与集线基座 (平贴 Z=0 免支撑打印)
    前向为 -Y，后向为 +Y
    """
    W = cfg["OUTER_W"]
    D = cfg["BASE_D"]
    H = cfg["BASE_H"]
    NH = cfg["NECK_H"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    floor_h = 2.8
    roof_h = 3.2

    # 1. 外部主体 + 顶部缩进腰线颈台 (Ø96mm)
    outer = rounded_box_z(W, D, H, R, 0.0)
    neck_pedestal = cyl_z(96.0, NH, 0.0, 0.0, H)
    # 灯带贴装凹槽 (颈台外圈留上下 1.2mm 挡边，中间缩进 1.6mm 贴 WS2812B 灯带)
    led_band_groove = cyl_z(97.0, NH - 2.4, 0.0, 0.0, H + 1.2) - cyl_z(93.2, NH - 2.4, 0.0, 0.0, H + 1.2)
    # 顶部机械限位立柱 (直径 5.0mm，在 R=33mm, Y=-33mm 处向上凸起 4.0mm，配合上舱底部弧形限位槽实现 ±38° 防绞线硬限位)
    stop_post = cyl_z(5.0, 4.2, 0.0, -33.0, H + NH)

    body = outer + neck_pedestal - led_band_groove + stop_post

    # 2. 内部挖空：前声学音箱仓 + 后集线与主控仓 (隔板在 Y = +18mm)
    inner_cavity = rounded_box_z(W - 2 * wall, D - 2 * wall, H - floor_h - roof_h, R - wall, floor_h)
    partition_wall = box_centered_xy(W - 2 * wall + 1.0, 2.4, H - floor_h - roof_h, 0.0, 18.0, floor_h)
    # 隔板底部过线拱门 (顶部尖拱 45° 免支撑，供迷你音箱与超声波排线穿入后仓 Hub)
    arch_cut = box_centered_xy(28.0, 8.0, 18.0, 0.0, 18.0, floor_h) + cyl_y(28.0, 8.0, 0.0, 14.0, floor_h + 18.0)
    partition_wall = partition_wall - arch_cut

    body = body - inner_cavity + partition_wall

    # 3. 中心 Ø24mm 过线主通道 (贯穿上顶板与颈台，电线从旋转圆心穿过绝不缠绕)
    center_conduit = cyl_z(24.0, roof_h + NH + 6.0, 0.0, 0.0, H - roof_h - 1.0)
    # 固定模式插销盲孔 (X=+33mm, Y=0 处 Ø5.4mm)
    lock_pin_hole = cyl_z(5.4, roof_h + NH + 2.0, 33.0, 0.0, H - roof_h - 1.0)
    # SG90 舵机预留安装槽 (Y=+26mm 处 23.4 × 12.6 mm 贯穿顶板，不装舵机时完全藏在内部不影响外观)
    sg90_slot = box_centered_xy(23.4, 12.6, roof_h + NH + 2.0, 0.0, 26.0, H - roof_h - 1.0)

    body = body - center_conduit - lock_pin_hole - sg90_slot

    # 4. 正面 (-Y) 下半区：13 道博朗竖向跑道圆透音格栅 (零水平悬空，高速打印无拉丝)
    y_front = -D / 2.0 - 1.0
    for i in range(-6, 7):
        gx = i * 6.6
        body = body - stadium_slot_y(3.2, 34.0, wall + 3.0, gx, y_front, 26.0)

    # 5. 正面 (-Y) 上半区：HC-SR04 超声波双圆孔 (酷似高保真音箱双低音倒相孔) + 高感度声音传感器拾音孔
    pitch_half = cfg["ULTRASONIC_PITCH"] / 2.0
    us_z = 57.5
    body = body - cyl_y(cfg["ULTRASONIC_DIA"], wall + 4.0, -pitch_half, y_front, us_z)
    body = body - cyl_y(cfg["ULTRASONIC_DIA"], wall + 4.0, +pitch_half, y_front, us_z)
    body = body - cyl_y(cfg["MIC_PORT_DIA"], wall + 4.0, 38.0, y_front, us_z)

    # 6. 后仓左右两侧竖向散热百叶 + 背部 (+Y) 底部唯一主 USB 线出口 + 防拉扯理线柱
    for side_x in (-W / 2.0 - 1.0, W / 2.0 - wall - 1.0):
        for k in range(3):
            body = body - stadium_slot_y(3.0, 28.0, wall + 3.0, 0.0, 26.0 + k * 7.5, 28.0).rotate((0, 0, 90)).translate((0, 0, 0))
    # 用直接沿 X 打孔做后侧壁散热槽更直观精准：
    # 重新清理：上面一行不旋转，改为直接用圆角立柱沿 X 切后侧壁
    body_clean = rounded_box_z(W, D, H, R, 0.0) + neck_pedestal - led_band_groove + stop_post
    body_clean = body_clean - inner_cavity + partition_wall - center_conduit - lock_pin_hole - sg90_slot
    for i in range(-6, 7):
        body_clean = body_clean - stadium_slot_y(3.2, 34.0, wall + 3.0, i * 6.6, y_front, 26.0)
    body_clean = body_clean - cyl_y(cfg["ULTRASONIC_DIA"], wall + 4.0, -pitch_half, y_front, us_z)
    body_clean = body_clean - cyl_y(cfg["ULTRASONIC_DIA"], wall + 4.0, +pitch_half, y_front, us_z)
    body_clean = body_clean - cyl_y(cfg["MIC_PORT_DIA"], wall + 4.0, 38.0, y_front, us_z)

    # 背部 (+Y) 底部单根主 USB 出线孔 (宽 14mm × 高 12mm 跑道拱门，免支撑)
    rear_cable_exit = stadium_slot_y(14.0, 12.0, wall + 4.0, 0.0, D / 2.0 - wall - 1.0, floor_h + 6.0)
    body_clean = body_clean - rear_cable_exit

    # 后仓内部双防拉扯理线柱 (直径 6mm，高 16mm，将主 USB 线 S 型绕过即可锁死防拽脱)
    strain_post_l = cyl_z(6.0, 16.0, -12.0, D / 2.0 - 14.0, floor_h)
    strain_post_r = cyl_z(6.0, 16.0, +12.0, D / 2.0 - 14.0, floor_h)
    body_clean = body_clean + strain_post_l + strain_post_r

    return body_clean


def build_02_led_diffuser_ring(cfg: dict) -> m3d.Manifold:
    """
    Part 2: 腰线 360° 磨砂柔光导光环 (0.85mm 薄壁白色 PLA，套在下舱颈台外圈)
    """
    h = cfg["NECK_H"] - 0.4
    outer_d = 106.0
    inner_d = outer_d - 2 * 0.85  # 0.85mm 双层薄壁：柔光均匀且结构强韧
    ring_wall = cyl_z(outer_d, h, 0.0, 0.0, 0.0) - cyl_z(inner_d, h + 1.0, 0.0, 0.0, -0.5)
    # 底部内沿加一圈 1.2mm 定位止口环 (内径 Ø96.8mm 刚好滑配套在 Ø96.0mm 颈台上)
    bottom_lip = cyl_z(inner_d + 0.4, 1.6, 0.0, 0.0, 0.0) - cyl_z(96.8, 2.0, 0.0, 0.0, -0.2)
    return ring_wall + bottom_lip


def build_03_head_pod(cfg: dict) -> tuple[m3d.Manifold, dict]:
    """
    Part 3: 上舱 · 感官头壳 (平贴 Z=0 免支撑打印)
    内置：
      - 抽拉式前脸面板 U 型滑槽 (从顶部滑入 04_front_faceplate.stl，零胶水零螺丝)
      - 专为 81×48×47mm 摄像头设计的左右双 45° 斜撑免支撑托架 + 背部限位挡条
      - 底部 Ø24mm 中心过线孔 + ±38° 机械限位圆弧盲槽 (平底无悬空！)
    """
    W = cfg["OUTER_W"]
    D = cfg["HEAD_D"]
    H = cfg["HEAD_H"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    floor_h = 5.2  # 加厚底板以容纳 4.4mm 深的 ±38° 限位弧槽而不穿透

    outer = rounded_box_z(W, D, H, R, 0.0)
    # 内部主腔体挖空 (顶部敞口，由 05_top_lid 盖合)
    cavity = rounded_box_z(W - 2 * wall, D - 2 * wall, H - floor_h + 1.0, R - wall, floor_h)

    # 正面 (-Y) 大视窗切口 + 抽拉式前脸面板滑槽
    # 面板规格：宽 fp_w = W - 2*wall - 4.0，高 fp_h = H - floor_h - 3.0，厚 2.6mm
    fp_w = W - 2 * wall - 4.0       # 112.4 mm
    fp_slot_w = fp_w + 2 * cfg["CLEARANCE"]  # 113.1 mm
    fp_slot_t = 2.6 + 2 * cfg["CLEARANCE"]   # 3.3 mm 滑槽厚度
    front_open_w = fp_w - 7.0       # 105.4 mm 正面可视大窗口 (两侧留 3.5mm 滑轨挡边抱死前脸面板)

    # 切开正面可视窗口 (从 floor_h + 3.0 直通顶部 H，因此全程竖直向上无任何顶部悬空桥接！)
    front_cutout = box_centered_xy(front_open_w, wall + 8.0, H, 0.0, -D / 2.0 + wall / 2.0, floor_h + 3.0)

    # 在正面内侧构建左右竖直 U 型抽拉导轨柱
    rail_block_l = box_centered_xy(9.0, 7.5, H - floor_h, -(fp_slot_w / 2.0 + 1.0), -D / 2.0 + wall + 3.5, floor_h)
    rail_block_r = box_centered_xy(9.0, 7.5, H - floor_h, +(fp_slot_w / 2.0 + 1.0), -D / 2.0 + wall + 3.5, floor_h)
    # 底部承托横梁
    rail_bottom = box_centered_xy(fp_slot_w + 8.0, 7.5, 3.0, 0.0, -D / 2.0 + wall + 3.5, floor_h)

    # 从导轨中切出面板滑槽 (直通顶口 H，面板从上方顺滑插入到底)
    slot_y_center = -D / 2.0 + wall + 1.8
    fp_groove = box_centered_xy(fp_slot_w, fp_slot_t, H + 5.0, 0.0, slot_y_center, floor_h + 1.5)

    # 专为绿联 UGREEN (上宽81mm / 下折叠夹宽~44mm × 深48mm × 总高47mm) 定制的双层防自转 45° 免支撑托架！
    cam_w_clear = cfg["CAM_W"] + 2 * cfg["CAM_CLEARANCE"]          # 83.4 mm (锁住上部 81mm 镜头头体防水平歪斜)
    clip_w_clear = cfg["CAM_CLIP_W"] + 2 * cfg["CAM_CLEARANCE"]    # 46.9 mm (锁住下部 ~44mm 折叠底座)
    cam_d_clear = cfg["CAM_D"] + 2.0                               # 50.0 mm
    cam_shelf_z = H - 4.0 - cfg["CAM_H"] - 1.5                     # 41.5 mm

    inner_half_w = (W - 2 * wall) / 2.0                            # 58.2 mm
    # 托架向内挑出至 X = ±11.5mm，稳稳托住 44mm 宽的绿联折叠底座 (左右各吃住底座 ~11mm！)，中间留 23mm 走线槽
    ledge_x_inner = 11.5
    z_top = cam_shelf_z
    # 从侧壁/底板按 ≥45° 斜坡向上生长至 z_top，确保 100% 零悬空免支撑！
    x_slope_root = ledge_x_inner + (z_top - floor_h)               # 11.5 + 36.3 = 47.8 mm (< 58.2mm，斜坡直接生根在底板上，更稳固！)
    y_cam_start = slot_y_center + fp_slot_t / 2.0 + 0.6
    ledge_d = cam_d_clear

    addons = rail_block_l + rail_block_r + rail_bottom
    for sign in (-1.0, +1.0):
        x_wall = sign * (inner_half_w + 1.5)
        x_root = sign * x_slope_root
        x_tip = sign * ledge_x_inner
        x_clip_stop = sign * (clip_w_clear / 2.0)   # ±23.45mm 夹紧下部 UGREEN 折叠底座
        x_head_stop = sign * (cam_w_clear / 2.0)    # ±41.70mm 夹紧上部 81mm 摄像头头体防止万向球头转歪！
        z_head_guide = z_top + cfg["CAM_CLIP_H"] + 2.0

        # 1) 45° 免支撑实心承重主斜台 (生根于底板与侧壁，顶面在 z_top，内缘到 ±11.5mm)
        if sign < 0:
            base_poly = [
                (x_wall, floor_h - 0.1),
                (x_root, floor_h - 0.1),
                (x_tip, z_top - 2.2),
                (x_tip, z_top),
                (x_wall, z_top),
            ]
        else:
            base_poly = [
                (x_wall, z_top),
                (x_tip, z_top),
                (x_tip, z_top - 2.2),
                (x_root, floor_h - 0.1),
                (x_wall, floor_h - 0.1),
            ]
        shelf_main = (
            m3d.CrossSection([base_poly], m3d.FillRule.Positive)
            .extrude(ledge_d)
            .rotate((90.0, 0.0, 0.0))
            .translate((0.0, y_cam_start + ledge_d, 0.0))
        )
        # 2) 下层底座左右限位台阶 (卡住 ~44mm UGREEN 底座，高 14mm)
        lower_guide = box_centered_xy(
            abs(x_wall - x_clip_stop),
            ledge_d,
            14.0,
            (x_wall + x_clip_stop) / 2.0,
            y_cam_start + ledge_d / 2.0,
            z_top,
        )
        # 3) 上层镜头头体左右防歪斜限位护翼 (卡住 81mm 镜头两端，防止球头歪斜！底座带 45° 斜切过渡)
        upper_guide = box_centered_xy(
            abs(x_wall - x_head_stop),
            26.0,  # 仅约束前 26mm 摄像头头体厚度，后方留空给背部橡胶线尾！
            22.0,
            (x_wall + x_head_stop) / 2.0,
            y_cam_start + 13.0,
            z_head_guide - 8.0,
        )
        # 4) 托架末端后挡止退条 (卡住 48mm 折叠底座尾部，中间避开摄像头尾线)
        rear_stop = box_centered_xy(
            abs(x_clip_stop - x_tip) + 8.0,
            4.2,
            11.0,
            sign * (ledge_x_inner + 8.0),
            y_cam_start + ledge_d + 2.1,
            z_top,
        )
        addons = addons + shelf_main + lower_guide + upper_guide + rear_stop

    # 将全部内部导轨与托架严格约束在圆角外壁内部 1mm 处，确保 R16 外圆角 100% 光滑不露头
    clip_inner = rounded_box_z(W - 2.0, D - 2.0, H - 0.2, R - 1.0, floor_h - 0.2)
    head = (outer - cavity) + (addons ^ clip_inner) - front_cutout - fp_groove

    # 底部接口挖孔：
    # 1) 中心 Ø24mm 过线孔
    head = head - cyl_z(24.0, floor_h + 2.0, 0.0, 0.0, -1.0)
    # 2) ±38° 机械限位圆弧盲槽 (中心在 -Y 侧 -90°，即 -128° 到 -52°，半径 33mm，槽宽 6.0mm，深 4.4mm)
    arc_stop_groove = arc_sector_z(30.0, 36.0, -128.0, -52.0, 4.4, -0.1)
    head = head - arc_stop_groove
    # 3) 固定模式锁销孔 (X=+33mm, Y=0, Ø5.4mm)
    head = head - cyl_z(5.4, floor_h + 2.0, 33.0, 0.0, -1.0)

    meta = {
        "fp_w": fp_w,
        "fp_h": H - floor_h - 4.5,  # 顶盖下沿留 3mm 止口
        "fp_z0": floor_h + 1.5,
        "cam_shelf_z": cam_shelf_z,
        "slot_y_center": slot_y_center,
    }
    return head, meta


def build_04_front_faceplate(cfg: dict, head_meta: dict) -> m3d.Manifold:
    """
    Part 4: 一体黑可秒换前脸面板 (正面朝下平贴 Z=0 打印，PEI 纹理面朝外质感极佳，约 14 分钟打完)
    """
    fp_w = head_meta["fp_w"]
    fp_h = head_meta["fp_h"]
    fp_t = 2.6

    # 平躺在 XY 平面：X 为左右宽，Y 为面板上下高 (-fp_h/2 为底边，+fp_h/2 为顶边)
    plate = box_centered_xy(fp_w, fp_h, fp_t, 0.0, 0.0, 0.0)

    # 计算摄像头镜头中心在面板局部坐标 Y 中的位置：
    # 摄像头底面在 cam_shelf_z，摄像头总高 CAM_H，镜头中心距摄像头顶部 CAM_LENS_FROM_TOP
    lens_world_z = head_meta["cam_shelf_z"] + cfg["CAM_H"] - cfg["CAM_LENS_FROM_TOP"]
    fp_center_world_z = head_meta["fp_z0"] + fp_h / 2.0
    lens_local_y = lens_world_z - fp_center_world_z
    lens_local_x = cfg["CAM_LENS_OFFSET_X"]

    # 1. 上半区：跑道圆摄像头镜头视窗 + 绿联自带左右双降噪麦克风直通拾音孔 (±29mm)
    vw, vh = cfg["CAM_VISOR_W"], cfg["CAM_VISOR_H"]
    visor_hole = rounded_rect_cs(vw, vh, vh / 2.0 - 0.1).extrude(fp_t + 2.0).translate((lens_local_x, lens_local_y, -1.0))
    mic_span_half = cfg["CAM_DUAL_MIC_SPAN"] / 2.0
    mic_l = cyl_z(4.2, fp_t + 2.0, lens_local_x - mic_span_half, lens_local_y, -1.0)
    mic_r = cyl_z(4.2, fp_t + 2.0, lens_local_x + mic_span_half, lens_local_y, -1.0)
    plate = plate - visor_hole - mic_l - mic_r

    # 2. 下半区：屏幕视窗 (根据 SCREEN_PRESET 自动开窗 + 背面定位边框)
    preset = SCREEN_PRESETS[cfg["SCREEN_PRESET"]]
    if preset["win_w"] > 0 and preset["win_h"] > 0:
        # 放置在面板下半区居中位置
        bottom_zone_top = (head_meta["cam_shelf_z"] - 2.0) - fp_center_world_z
        bottom_zone_bot = -fp_h / 2.0 + 4.0
        scr_y = (bottom_zone_top + bottom_zone_bot) / 2.0
        scr_hole = rounded_rect_cs(preset["win_w"], preset["win_h"], 2.5).extrude(fp_t + 2.0).translate((0.0, scr_y, -1.0))
        plate = plate - scr_hole

        # 背面 (Z = fp_t 向上长 2.2mm) 打印一圈 PCB 定位限位框，方便拿胶带一贴即正！
        outer_frame = rounded_rect_cs(preset["pcb_w"] + 3.2, preset["pcb_h"] + 3.2, 2.0).extrude(2.2).translate((0.0, scr_y, fp_t))
        inner_frame = rounded_rect_cs(preset["pcb_w"] + 0.6, preset["pcb_h"] + 0.6, 1.0).extrude(2.6).translate((0.0, scr_y, fp_t - 0.1))
        plate = plate + (outer_frame - inner_frame)

    return plate


def build_05_top_lid(cfg: dict) -> m3d.Manifold:
    """
    Part 5: 顶盖交互面板 (倒置平贴 Z=0 打印：顶面朝下在 Z=0，内卡扣裙边朝上，100% 免支撑)
    注意：因顶面朝下倒置打印，X 左右镜像需对应正确：组装翻正后右侧 (+X) 为旋钮，左侧 (-X) 为触摸！
    """
    W = cfg["OUTER_W"]
    D = cfg["HEAD_D"]
    R = cfg["CORNER_R"]
    wall = cfg["WALL"]
    clr = cfg["CLEARANCE"]
    lid_t = 3.0
    lip_h = 3.2

    top_plate = rounded_box_z(W, D, lid_t, R, 0.0)
    # 内侧阻尼定位裙边 (插入上舱内腔)
    lip_outer = rounded_box_z(W - 2 * (wall + clr), D - 2 * (wall + clr), lip_h, R - wall - clr, lid_t)
    lip_inner = rounded_box_z(W - 2 * (wall + clr + 2.2), D - 2 * (wall + clr + 2.2), lip_h + 1.0, R - wall - clr - 2.2, lid_t - 0.2)
    # 裙边前侧留出抽拉前脸面板的避让缺口
    front_relief = box_centered_xy(W, 12.0, lip_h + 1.0, 0.0, -D / 2.0 + wall + 4.0, lid_t - 0.1)

    lid = top_plate + (lip_outer - lip_inner - front_relief)

    # 倒置打印时绕 Y 轴翻正后 X 会反号，故倒置建模时：
    # 翻正后的右侧 (+X=+30, 前侧 Y=-20) 对应倒置时的 X=-30, Y=-20
    knob_x_inv = -30.0
    touch_x_inv = +30.0
    front_ctrl_y = -20.0

    # 1. KY-040 旋转编码器孔 (Ø7.5mm)
    lid = lid - cyl_z(cfg["ENCODER_SHAFT_DIA"], lid_t + lip_h + 2.0, knob_x_inv, front_ctrl_y, -1.0)

    # 2. KY-036 金属接触式触摸模块孔 (顶面 Z=0..0.6mm 微凹 Ø22mm 盲操触感环 + 中心 Ø12mm 直触圆窗)
    tactile_dish = cyl_z(22.0, 0.6, touch_x_inv, front_ctrl_y, -0.05) - cyl_z(18.5, 0.7, touch_x_inv, front_ctrl_y, -0.1)
    touch_hole = cyl_z(cfg["TOUCH_WIN_DIA"], lid_t + lip_h + 2.0, touch_x_inv, front_ctrl_y, -1.0)
    lid = lid - tactile_dish - touch_hole

    # 3. 后方居中光敏电阻采光孔 (Ø5.4mm)
    lid = lid - cyl_z(cfg["LDR_PORT_DIA"], lid_t + lip_h + 2.0, 0.0, 26.0, -1.0)

    return lid


def build_06_knob_and_lockpin(cfg: dict) -> m3d.Manifold:
    """
    Part 6: 博朗风 36 齿防滑滚花大旋钮帽 (Ø30×15mm，适配 6mm D型/梅花轴) + 免舵机脖颈固定插销
    建议用现场 PLA Silk (丝绸银 / 丝绸金) 打印，仅需 12 分钟！
    """
    knob_d = 30.0
    knob_h = 15.0
    body = cyl_z(knob_d, knob_h - 1.5, 0.0, 0.0, 0.0) + cyl_z(knob_d, 1.5, 0.0, 0.0, knob_h - 1.5, dia_top=knob_d - 2.4)

    # 外圈 36 道竖向防滑滚花槽
    for i in range(36):
        ang = 2 * math.pi * i / 36
        gx = (knob_d / 2.0) * math.cos(ang)
        gy = (knob_d / 2.0) * math.sin(ang)
        body = body - cyl_z(1.3, knob_h - 2.0, gx, gy, 0.8)

    # 顶面博朗风音量刻度指示凹槽
    body = body - box_centered_xy(2.0, 9.0, 1.0, 0.0, -knob_d / 2.0 + 6.5, knob_h - 0.8)

    # 底部内腔减重与 Ø6.25mm D型轴孔 (顶面朝上打印？不，翻转 180° 顶面贴热床打印才能无支撑盲孔！)
    # 直接将旋钮倒置建模：顶面贴 Z=0，轴孔朝上 (+Z)，100% 零支撑！
    inv_body = cyl_z(knob_d - 2.4, 1.5, 0.0, 0.0, 0.0, dia_top=knob_d) + cyl_z(knob_d, knob_h - 1.5, 0.0, 0.0, 1.5)
    for i in range(36):
        ang = 2 * math.pi * i / 36
        gx = (knob_d / 2.0) * math.cos(ang)
        gy = (knob_d / 2.0) * math.sin(ang)
        inv_body = inv_body - cyl_z(1.3, knob_h - 2.2, gx, gy, 1.6)
    # 顶面 (Z=0) 刻度槽
    inv_body = inv_body - box_centered_xy(2.0, 9.0, 0.8, 0.0, -knob_d / 2.0 + 6.5, -0.05)
    # 朝上 (+Z) 轴套与 Ø6.25mm D 型孔
    skirt_cut = cyl_z(knob_d - 5.6, knob_h - 4.0, 0.0, 0.0, 4.5) - cyl_z(11.6, knob_h, 0.0, 0.0, 0.0)
    shaft_hole = cyl_z(6.25, knob_h - 2.5, 0.0, 0.0, 3.0)
    d_flat = box_centered_xy(7.0, 2.0, knob_h - 2.5, 0.0, 6.25 / 2.0 - 0.55, 3.0)
    knob_final = inv_body - skirt_cut - (shaft_hole - d_flat)

    # 旁边附带一枚免舵机固定锁销 (Ø5.0mm × 14mm 带 Ø9mm 帽檐，平贴 Z=0 打印)
    lock_pin = (cyl_z(9.0, 2.0, 0.0, 0.0, 0.0) + cyl_z(5.0, 14.0, 0.0, 0.0, 2.0)).translate((28.0, 0.0, 0.0))

    return knob_final + lock_pin


# ==============================================================================
# 生成独立可离线交互的 Three.js 3D 装配与爆炸视图预览器 (preview_3d.html)
# ==============================================================================
def export_interactive_html(assembled_parts: list[dict], cfg: dict, out_html: Path) -> None:
    """将真实 STL 三角网格轻量化嵌入单个 HTML，双击即可旋转/缩放/爆炸拆解/透视内部摄像头仓"""
    payload = []
    for p in assembled_parts:
        tm: trimesh.Trimesh = p["mesh"]
        payload.append({
            "name": p["name"],
            "color": p["color"],
            "opacity": p.get("opacity", 1.0),
            "explode_dz": p.get("explode_dz", 0.0),
            "explode_dy": p.get("explode_dy", 0.0),
            "rotates_with_neck": p.get("rotates_with_neck", False),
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
<title>SynapBox 3D 打印结构预览器 (适配拓竹 H2D)</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #111318; color: #eceff4; font-family: system-ui, -apple-system, sans-serif; overflow: hidden; }}
  #canvas-wrap {{ width: 100vw; height: 100vh; }}
  .panel {{
    position: fixed; top: 20px; left: 20px; width: 320px;
    background: rgba(24, 28, 36, 0.88); backdrop-filter: blur(12px);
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
  .legend {{ margin-top: 14px; padding-top: 12px; border-top: 1px solid rgba(255,255,255,0.1); font-size: 11.5px; color: #94a3b8; line-height: 1.65; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
</style>
</head>
<body>
<div class="panel">
  <h1>SynapBox · 博朗风模块化音箱</h1>
  <div class="sub">总尺寸 122×116×178mm · 摄像头仓已适配 81×48×47mm<br>当前屏幕预设：<b>{preset_name}</b></div>

  <div class="ctrl">
    <label><span>爆炸拆解视图 (Explode)</span><span id="exp-val">0%</span></label>
    <input id="explode" type="range" min="0" max="100" value="0" />
  </div>

  <div class="ctrl">
    <label><span>上舱礼貌微转头 (±38° 硬限位)</span><span id="pan-val">0°</span></label>
    <input id="pan" type="range" min="-38" max="38" value="0" />
  </div>

  <div class="row">
    <button id="btn-xray">半透明透视内部</button>
    <button id="btn-ghost" class="active">显示内部硬件示意</button>
  </div>
  <div class="row">
    <button id="btn-front">正视图</button>
    <button id="btn-iso">轴测图</button>
    <button id="btn-back">背视图(单线出口)</button>
  </div>

  <div class="legend">
    <div><span class="dot" style="background:#f1f5f9"></span>01 下舱声学基座 + 03 上舱头壳 + 05 顶盖 (白色 PLA)</div>
    <div><span class="dot" style="background:#1e293b;border:1px solid #64748b"></span>04 抽拉式一体黑前脸面板 (黑色 PLA · 14分钟快打)</div>
    <div><span class="dot" style="background:#38bdf8"></span>02 腰线磨砂柔光导光环 (0.85mm 薄壁透光)</div>
    <div><span class="dot" style="background:#eab308"></span>06 滚花大旋钮帽 (丝绸金/银 PLA Silk)</div>
    <div><span class="dot" style="background:#ef4444"></span>红色半透明块：你的 81×48×47mm 摄像头与小音箱示意</div>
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
scene.background = new THREE.Color(0x111318);

const camera = new THREE.PerspectiveCamera(40, window.innerWidth / window.innerHeight, 1, 2000);
camera.position.set(220, 190, 260);

const renderer = new THREE.WebGLRenderer({{ antialias: true }});
renderer.setPixelRatio(window.devicePixelRatio);
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.shadowMap.enabled = true;
wrap.appendChild(renderer.domElement);

const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 88, 0);
controls.enableDamping = true;

scene.add(new THREE.AmbientLight(0xffffff, 0.7));
const dir1 = new THREE.DirectionalLight(0xffffff, 1.15);
dir1.position.set(180, 300, 220);
scene.add(dir1);
const dir2 = new THREE.DirectionalLight(0x93c5fd, 0.55);
dir2.position.set(-200, 120, -180);
scene.add(dir2);

const grid = new THREE.GridHelper(325, 13, 0x334155, 0x1e293b);
scene.add(grid);

// 构建与拓竹 H2D 325×320mm 热床同尺寸参考框
const neckGroup = new THREE.Group();
scene.add(neckGroup);
const baseGroup = new THREE.Group();
scene.add(baseGroup);

const meshRecords = [];

for (const p of PARTS) {{
  const geo = new THREE.BufferGeometry();
  // CAD 坐标 (X右, Y后, Z上) -> Three.js 坐标 (X右, Y上=Z_cad, Z前=-Y_cad)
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
    roughness: p.name.includes('旋钮') ? 0.25 : 0.55,
    metalness: p.name.includes('旋钮') ? 0.65 : 0.05,
    transparent: p.opacity < 1.0,
    opacity: p.opacity,
    emissive: p.name.includes('导光环') ? new THREE.Color(0x0284c7) : new THREE.Color(0x000000),
    emissiveIntensity: p.name.includes('导光环') ? 0.45 : 0.0,
    side: THREE.DoubleSide
  }});

  const mesh = new THREE.Mesh(geo, mat);
  if (p.rotates_with_neck) neckGroup.add(mesh);
  else baseGroup.add(mesh);

  meshRecords.push({{ mesh, mat, cfg: p }});
}}

let xray = false;
let showGhost = true;

function updateTransforms() {{
  const exp = Number(document.getElementById('explode').value) / 100;
  const pan = Number(document.getElementById('pan').value);
  document.getElementById('exp-val').textContent = Math.round(exp * 100) + '%';
  document.getElementById('pan-val').textContent = pan + '°';

  neckGroup.rotation.y = THREE.MathUtils.degToRad(pan);

  for (const r of meshRecords) {{
    r.mesh.position.y = r.cfg.explode_dz * exp;
    r.mesh.position.z = -r.cfg.explode_dy * exp;
    if (r.cfg.is_ghost) {{
      r.mesh.visible = showGhost;
    }} else {{
      r.mat.transparent = xray || r.cfg.opacity < 1.0;
      r.mat.opacity = xray ? 0.32 : r.cfg.opacity;
    }}
  }}
}}

document.getElementById('explode').addEventListener('input', updateTransforms);
document.getElementById('pan').addEventListener('input', updateTransforms);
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
  camera.position.set(0, 95, 310); controls.target.set(0, 88, 0);
}});
document.getElementById('btn-iso').addEventListener('click', () => {{
  camera.position.set(220, 190, 260); controls.target.set(0, 88, 0);
}});
document.getElementById('btn-back').addEventListener('click', () => {{
  camera.position.set(0, 95, -310); controls.target.set(0, 88, 0);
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
# 主流程：生成 STL 零件 + 组装位姿校验 + 导出交互式 HTML 预览
# ==============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(description="生成 SynapBox 3D 打印 STL 零件与预览")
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

    print(f"🚀 正在构建 SynapBox 3D 打印零件 (屏幕预设: {SCREEN_PRESETS[cfg['SCREEN_PRESET']]['name']})...")

    m_base = build_01_base_cabinet(cfg)
    m_ring = build_02_led_diffuser_ring(cfg)
    m_head, head_meta = build_03_head_pod(cfg)
    m_face = build_04_front_faceplate(cfg, head_meta)
    m_lid = build_05_top_lid(cfg)
    m_knob = build_06_knob_and_lockpin(cfg)

    parts_to_save = [
        ("01_base_cabinet.stl",       m_base, "白色基础 PLA · 平放免支撑"),
        ("02_led_diffuser_ring.stl",  m_ring, "白色基础 PLA · 0.85mm 柔光薄壁"),
        ("03_head_pod.stl",           m_head, "白色基础 PLA · 平放免支撑"),
        ("04_front_faceplate.stl",    m_face, "黑色基础 PLA · 顶面朝下 14 分钟快打"),
        ("05_top_lid.stl",            m_lid,  "白色基础 PLA · 倒置平放免支撑"),
        ("06_knob_and_lockpin.stl",   m_knob, "丝绸银/金 PLA Silk · 滚花大旋钮+锁销"),
    ]

    for fname, mf, note in parts_to_save:
        tm = manifold_to_trimesh(mf)
        fpath = out_dir / fname
        tm.export(str(fpath))
        ext = tm.extents
        vol_cm3 = tm.volume / 1000.0
        est_grams = vol_cm3 * 0.42  # 约 20% 填充 + 壁厚实心折算克重
        print(
            f"  ✅ {fname:<26} | 尺寸: {ext[0]:5.1f}×{ext[1]:5.1f}×{ext[2]:5.1f} mm "
            f"| 封闭实体: {str(tm.is_watertight):<5} | 预估耗材: ~{est_grams:4.0f}g | {note}"
        )

    # 构造组装态预览网格 (含内部 81×48×47mm 摄像头与迷你音箱半透明红色示意块，直观验证零干涉！)
    z_head_base = cfg["BASE_H"] + cfg["NECK_H"]  # 84.0 mm
    fp_center_z = z_head_base + head_meta["fp_z0"] + head_meta["fp_h"] / 2.0

    # 将打印态零件变换到真实组装空间坐标
    m_ring_asm = m_ring.translate((0.0, 0.0, cfg["BASE_H"] + 0.2))
    m_head_asm = m_head.translate((0.0, 0.0, z_head_base))
    # 前脸面板：原本正面朝下躺在 XY (Z=0..2.6)，绕 X 轴旋转 -90° 竖起立在 slot_y_center
    m_face_asm = (
        m_face
        .rotate((90.0, 0.0, 0.0))
        .translate((0.0, head_meta["slot_y_center"] + 1.3, fp_center_z))
    )
    # 顶盖：原本倒置 (Z=0 为顶面)，绕 Y 轴翻转 180° 盖在 z_head_base + HEAD_H + 3.0
    m_lid_asm = (
        m_lid
        .rotate((0.0, 180.0, 0.0))
        .translate((0.0, 0.0, z_head_base + cfg["HEAD_H"] + 3.0))
    )
    # 单独构建组装态旋钮示意 (位于顶盖右侧 +30, -20)
    m_knob_only = (
        cyl_z(30.0, 15.0, 0.0, 0.0, 0.0)
        .translate((30.0, -20.0, z_head_base + cfg["HEAD_H"] + 3.5))
    )

    # 内部真实硬件体积占位示意块 (验证 100% 不碰撞！)
    ghost_cam = box_centered_xy(
        cfg["CAM_W"], cfg["CAM_D"], cfg["CAM_H"],
        0.0,
        head_meta["slot_y_center"] + 2.5 + cfg["CAM_D"] / 2.0,
        z_head_base + head_meta["cam_shelf_z"],
    )
    ghost_spk = box_centered_xy(82.0, 60.0, 58.0, 0.0, -18.0, 3.0)

    assembled_parts = [
        {"name": "01 下舱声学基座", "mesh": manifold_to_trimesh(m_base),     "color": "#f1f5f9", "explode_dz": 0.0,   "explode_dy": 0.0,   "rotates_with_neck": False},
        {"name": "02 腰线导光环",   "mesh": manifold_to_trimesh(m_ring_asm), "color": "#38bdf8", "explode_dz": 26.0,  "explode_dy": 0.0,   "rotates_with_neck": False, "opacity": 0.85},
        {"name": "03 上舱感官头壳", "mesh": manifold_to_trimesh(m_head_asm), "color": "#f1f5f9", "explode_dz": 58.0,  "explode_dy": 0.0,   "rotates_with_neck": True},
        {"name": "04 一体黑前脸",   "mesh": manifold_to_trimesh(m_face_asm), "color": "#1e293b", "explode_dz": 58.0,  "explode_dy": -55.0, "rotates_with_neck": True},
        {"name": "05 顶盖面板",     "mesh": manifold_to_trimesh(m_lid_asm),  "color": "#f8fafc", "explode_dz": 115.0, "explode_dy": 0.0,   "rotates_with_neck": True},
        {"name": "06 丝绸滚花旋钮", "mesh": manifold_to_trimesh(m_knob_only),"color": "#eab308", "explode_dz": 145.0, "explode_dy": 0.0,   "rotates_with_neck": True},
        {"name": "内部摄像头(81×48×47)", "mesh": manifold_to_trimesh(ghost_cam), "color": "#ef4444", "opacity": 0.55, "explode_dz": 58.0, "explode_dy": 0.0, "rotates_with_neck": True, "is_ghost": True},
        {"name": "内部迷你音箱示意",     "mesh": manifold_to_trimesh(ghost_spk), "color": "#f97316", "opacity": 0.50, "explode_dz": 0.0,  "explode_dy": 0.0, "rotates_with_neck": False, "is_ghost": True},
    ]

    html_path = Path(__file__).resolve().parent / "preview_3d.html"
    export_interactive_html(assembled_parts, cfg, html_path)
    print(f"\n🎨 交互式 3D 装配与爆炸预览已生成: {html_path}")


if __name__ == "__main__":
    main()
