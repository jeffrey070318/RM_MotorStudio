"""多品牌 CAN 电机协议编解码器、寄存器字典与中文故障诊断。"""

from __future__ import annotations

from dataclasses import dataclass
import math
import struct
import time

from core.can_types import (
    CANFrame,
    ControlCommand,
    ControlMode,
    MotorBrand,
    MotorConfig,
    MotorState,
)

TWO_PI = 2.0 * math.pi
RPM_TO_RAD_S = TWO_PI / 60.0
DEG_TO_RAD = math.pi / 180.0


def clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else (hi if value > hi else value)


def float_to_uint(x: float, x_min: float, x_max: float, bits: int) -> int:
    if not math.isfinite(x):
        x = 0.0
    x = clamp(x, x_min, x_max)
    span = x_max - x_min
    max_int = (1 << bits) - 1
    return int(round((x - x_min) * max_int / span))


def uint_to_float(x_int: int, x_min: float, x_max: float, bits: int) -> float:
    max_int = (1 << bits) - 1
    return ((x_int & max_int) * (x_max - x_min) / max_int) + x_min


# ---------------------------------------------------------------------------
# 达妙状态码与寄存器表（对齐 DM-J4310-2EC V1.2 使用说明书 V1.4）
# ---------------------------------------------------------------------------

DM_STATE_DESC: dict[int, tuple[str, bool]] = {
    0x0: ("已失能（放松状态）", False),
    0x1: ("已使能（运行中）", False),
    0x8: ("过压保护 — 请检查供电电压是否过高", True),
    0x9: ("欠压保护 — 请检查电池或电源电压是否偏低", True),
    0xA: ("过流保护 — 可能堵转或力矩过大，请检查机械卡阻", True),
    0xB: ("驱动板 MOS 过温 — 请停机散热", True),
    0xC: ("电机线圈过温 — 请停机散热", True),
    0xD: ("通信超时丢失 — 检查 CAN 线或降低超时限制", True),
    0xE: ("电机过载保护 — 请减小负载或限幅后清错", True),
}


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """参数寄存器描述（供参数设置页表格自动生成）。"""

    address: int
    code: str
    label: str
    value_type: str  # "float" 或 "uint32" 或 "uint8"
    writable: bool
    unit: str
    hint: str


DM_PARAM_SPECS: tuple[ParamSpec, ...] = (
    ParamSpec(0x0A, "CTRL_MODE", "控制模式", "uint32", True, "枚举", "1=MIT  2=位置速度  3=速度  4=力位混控(PVT)"),
    ParamSpec(0x08, "ESC_ID", "电机接收 ID (CAN ID)", "uint32", True, "HEX", "发送控制指令用的 ID（如 1）"),
    ParamSpec(0x07, "MST_ID", "主机反馈 ID", "uint32", True, "HEX", "电机回复反馈帧用的 ID（如 0x11）"),
    ParamSpec(0x15, "PMAX", "位置映射量程 PMAX", "float", True, "rad", "须与上位机/下位机代码量程完全一致"),
    ParamSpec(0x16, "VMAX", "速度映射量程 VMAX", "float", True, "rad/s", "须与上位机/下位机代码量程完全一致"),
    ParamSpec(0x17, "TMAX", "扭矩映射量程 TMAX", "float", True, "N·m", "须与上位机/下位机代码量程完全一致"),
    ParamSpec(0x09, "TIMEOUT", "通信超时保护时间", "uint32", True, "50μs", "设为 0 关闭超时报警，常用 50000"),
    ParamSpec(0x00, "UV_Value", "欠压保护阈值", "float", True, "V", "低于此电压报错（24V 系统常用 18V）"),
    ParamSpec(0x02, "OT_Value", "过温保护阈值", "float", True, "℃", "范围 [80, 200)"),
    ParamSpec(0x03, "OC_Value", "过流保护系数", "float", True, "比例", "范围 (0, 1.0)，默认 0.8"),
    ParamSpec(0x19, "KP_ASR", "速度环 Kp", "float", True, "", "内部速度环比例增益"),
    ParamSpec(0x1A, "KI_ASR", "速度环 Ki", "float", True, "", "内部速度环积分增益"),
    ParamSpec(0x1B, "KP_APR", "位置环 Kp", "float", True, "", "内部位置环比例增益"),
    ParamSpec(0x1C, "KI_APR", "位置环 Ki", "float", True, "", "内部位置环积分增益"),
    ParamSpec(0x23, "can_br", "CAN 波特率编码", "uint32", True, "枚举", "0=125K 3=500K 4=1M（谨慎修改！）"),
    ParamSpec(0x3C, "VBus", "当前母线电压", "float", False, "V", "只读：实时供电电压"),
    ParamSpec(0x50, "p_m", "电机当前精确位置", "float", False, "rad", "只读：当前轴位置"),
)

ROBSTRIDE_PARAM_SPECS: tuple[ParamSpec, ...] = (
    ParamSpec(0x7005, "run_mode", "运行模式", "uint8", True, "枚举", "0=运控MIT  1=PP位置  2=速度  3=电流  5=CSP位置"),
    ParamSpec(0x700B, "limit_torque", "转矩限制", "float", True, "N·m", "最大输出力矩安全上限"),
    ParamSpec(0x7017, "limit_spd", "CSP 位置限速", "float", True, "rad/s", "位置模式运行最高速度"),
    ParamSpec(0x7018, "limit_cur", "速度/位置限流", "float", True, "A", "速度/位置模式电流上限"),
    ParamSpec(0x7024, "pp_vel_max", "PP 模式最大速度", "float", True, "rad/s", "插补位置规划速度上限"),
    ParamSpec(0x7025, "pp_acc_set", "PP 模式加速度", "float", True, "rad/s²", "插补位置加速度"),
    ParamSpec(0x7019, "mech_pos", "当前机械位置", "float", False, "rad", "只读：负载端机械角"),
    ParamSpec(0x701B, "mech_vel", "当前机械转速", "float", False, "rad/s", "只读：负载端转速"),
    ParamSpec(0x701C, "vbus", "当前母线电压", "float", False, "V", "只读：电源电压"),
)

ROBSTRIDE_FAULT_NAMES: tuple[tuple[int, str], ...] = (
    (1 << 0, "欠压"),
    (1 << 1, "驱动芯片故障"),
    (1 << 2, "过温"),
    (1 << 3, "磁编码器故障"),
    (1 << 4, "堵转过载"),
    (1 << 5, "未标定"),
)


def decode_robstride_faults(bits: int) -> str:
    if bits == 0:
        return "正常"
    names = [name for mask, name in ROBSTRIDE_FAULT_NAMES if bits & mask]
    return " / ".join(names) if names else f"未知故障(0x{bits:02X})"


# ---------------------------------------------------------------------------
# 达妙 DM 系列协议编码与解码
# ---------------------------------------------------------------------------

def dm_mode_offset(mode: ControlMode) -> int:
    if mode == ControlMode.POSITION:
        return 0x100
    if mode == ControlMode.VELOCITY:
        return 0x200
    if mode == ControlMode.PVT:
        return 0x300
    return 0x000


def dm_make_special_cmd(cfg: MotorConfig, cmd_byte: int, mode: ControlMode = ControlMode.MIT) -> CANFrame:
    can_id = (cfg.tx_id + dm_mode_offset(mode)) & 0x7FF
    data = bytes((0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, cmd_byte))
    return CANFrame(can_id=can_id, data=data, is_ext=False, direction="TX")


def dm_pack_mit(cfg: MotorConfig, pos: float, vel: float, kp: float, kd: float, torque: float) -> CANFrame:
    lim = cfg.limits
    sign = -1.0 if cfg.reverse else 1.0
    p_u = float_to_uint(sign * (pos + cfg.zero_offset_rad), -lim.pos_max_rad, lim.pos_max_rad, 16)
    v_u = float_to_uint(sign * vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12)
    kp_u = float_to_uint(kp, 0.0, lim.kp_max, 12)
    kd_u = float_to_uint(kd, 0.0, lim.kd_max, 12)
    t_u = float_to_uint(sign * torque, -lim.torque_max_nm, lim.torque_max_nm, 12)
    data = bytes((
        (p_u >> 8) & 0xFF,
        p_u & 0xFF,
        (v_u >> 4) & 0xFF,
        ((v_u & 0x0F) << 4) | ((kp_u >> 8) & 0x0F),
        kp_u & 0xFF,
        (kd_u >> 4) & 0xFF,
        ((kd_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F),
        t_u & 0xFF,
    ))
    return CANFrame(can_id=cfg.tx_id & 0x7FF, data=data, is_ext=False, direction="TX")


def dm_pack_pos_vel(cfg: MotorConfig, pos: float, vel_limit: float) -> CANFrame:
    sign = -1.0 if cfg.reverse else 1.0
    p = sign * (pos + cfg.zero_offset_rad)
    v = abs(vel_limit)
    return CANFrame(can_id=(0x100 + cfg.tx_id) & 0x7FF, data=struct.pack("<ff", p, v), direction="TX")


def dm_pack_vel(cfg: MotorConfig, vel: float) -> CANFrame:
    sign = -1.0 if cfg.reverse else 1.0
    return CANFrame(can_id=(0x200 + cfg.tx_id) & 0x7FF, data=struct.pack("<f", sign * vel), direction="TX")


def dm_pack_pvt(cfg: MotorConfig, pos: float, vel_limit: float, current_ratio: float) -> CANFrame:
    sign = -1.0 if cfg.reverse else 1.0
    p = sign * (pos + cfg.zero_offset_rad)
    v_u16 = int(round(clamp(abs(vel_limit), 0.0, 100.0) * 100.0))
    i_u16 = int(round(clamp(current_ratio, 0.0, 1.0) * 10000.0))
    return CANFrame(can_id=(0x300 + cfg.tx_id) & 0x7FF, data=struct.pack("<fHH", p, v_u16, i_u16), direction="TX")


def dm_make_param_read(tx_id: int, rid: int) -> CANFrame:
    data = bytes((tx_id & 0xFF, (tx_id >> 8) & 0xFF, 0x33, rid & 0xFF, 0, 0, 0, 0))
    return CANFrame(can_id=0x7FF, data=data, direction="TX")


def dm_make_param_write(tx_id: int, rid: int, value: float | int, value_type: str) -> CANFrame:
    raw = struct.pack("<f", float(value)) if value_type == "float" else struct.pack("<I", int(value))
    data = bytes((tx_id & 0xFF, (tx_id >> 8) & 0xFF, 0x55, rid & 0xFF)) + raw
    return CANFrame(can_id=0x7FF, data=data, direction="TX")


def dm_make_param_save(tx_id: int) -> CANFrame:
    data = bytes((tx_id & 0xFF, (tx_id >> 8) & 0xFF, 0xAA, 0x01, 0, 0, 0, 0))
    return CANFrame(can_id=0x7FF, data=data, direction="TX")


def dm_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> tuple[bool, tuple[int, bytes] | None]:
    """解析达妙反馈帧或 0x7FF 参数应答帧；返回 (是否匹配状态更新, 可选参数应答(rid, raw4))。"""
    if frame.is_ext or frame.can_id != cfg.rx_id or len(frame.data) < 8:
        return False, None
    d = frame.data
    # 判断是否为 0x7FF 读/写/存参数应答帧（前两字节等于 tx_id 小端，且 D[2] 为 0x33/0x55/0xAA）
    resp_tx_id = d[0] | (d[1] << 8)
    if resp_tx_id == cfg.tx_id and d[2] in (0x33, 0x55, 0xAA):
        return False, (d[3], d[4:8])

    err_code = (d[0] >> 4) & 0x0F
    p_u = (d[1] << 8) | d[2]
    v_u = (d[3] << 4) | (d[4] >> 4)
    t_u = ((d[4] & 0x0F) << 8) | d[5]

    lim = cfg.limits
    sign = -1.0 if cfg.reverse else 1.0
    raw_pos = sign * uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16)
    state.raw_pos_rad = raw_pos
    state.pos_rad = raw_pos - cfg.zero_offset_rad
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12)
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12)
    state.mos_temp_c = float(d[6])
    state.rotor_temp_c = float(d[7])
    state.state_code = err_code
    desc, is_fault = DM_STATE_DESC.get(err_code, (f"状态码 0x{err_code:X}", err_code >= 8))
    state.enabled = err_code == 0x1
    state.has_fault = is_fault
    state.state_text = "运行中" if err_code == 0x1 else ("故障" if is_fault else "已失能")
    state.fault_text = desc
    state.online = True
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True, None


# ---------------------------------------------------------------------------
# 大疆 DJI 系列协议编码与解码（对齐 JustFrame dji_motor.c）
# ---------------------------------------------------------------------------

def dji_resolve_group(cfg: MotorConfig) -> tuple[int, int]:
    """返回大疆合帧的 (tx_group_id, slot_0_to_3)。"""
    idx = max(0, cfg.tx_id - 1)
    slot = idx % 4
    v = cfg.proto_variant
    if v == "gm6020_volt":
        return (0x1FF if idx < 4 else 0x2FF), slot
    if v == "gm6020_curr":
        return (0x1FE if idx < 4 else 0x2FE), slot
    return (0x200 if idx < 4 else 0x1FF), slot


def dji_current_to_raw(cfg: MotorConfig, current_a: float) -> int:
    sign = -1.0 if cfg.reverse else 1.0
    v = cfg.proto_variant
    if v == "m3508":
        return int(round(clamp(sign * current_a * (16384.0 / 20.0), -16384.0, 16384.0)))
    if v == "m2006":
        return int(round(clamp(sign * current_a * (10000.0 / 10.0), -10000.0, 10000.0)))
    if v == "gm6020_curr":
        return int(round(clamp(sign * current_a * (16384.0 / 3.0), -16384.0, 16384.0)))
    # gm6020_volt: 把输入直接按电压指令值限幅在 ±25000
    return int(round(clamp(sign * current_a, -25000.0, 25000.0)))


def dji_raw_to_current(cfg: MotorConfig, raw: int) -> float:
    v = cfg.proto_variant
    if v == "m3508":
        return raw * (20.0 / 16384.0)
    if v == "m2006":
        return raw * (10.0 / 10000.0)
    return raw * (3.0 / 16384.0)


def dji_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> bool:
    if frame.is_ext or frame.can_id != cfg.rx_id or len(frame.data) < 8:
        return False
    ecd, rpm, raw_curr, temp_c, _ = struct.unpack(">HhhBB", frame.data[:8])
    if ecd >= 8192:
        return False
    if state.rx_count > 0:
        delta = ecd - state.raw_ecd
        if delta > 4096:
            state.rounds -= 1
        elif delta < -4096:
            state.rounds += 1
    state.raw_ecd = ecd
    sign = -1.0 if cfg.reverse else 1.0
    gear = cfg.gear_ratio if cfg.gear_ratio > 0.0 else 1.0
    rotor_total_rad = state.rounds * TWO_PI + (ecd / 8192.0) * TWO_PI
    raw_pos = sign * rotor_total_rad / gear
    state.raw_pos_rad = raw_pos
    state.pos_rad = raw_pos - cfg.zero_offset_rad
    state.vel_rad_s = sign * rpm * RPM_TO_RAD_S / gear
    state.current_a = sign * dji_raw_to_current(cfg, raw_curr)
    # 估算输出轴力矩方便统一显示（M3508 约 0.3 N·m/A，M2006 约 0.18 N·m/A，GM6020 约 0.741 N·m/A）
    kt = 0.3 if cfg.proto_variant == "m3508" else (0.18 if cfg.proto_variant == "m2006" else 0.741)
    state.torque_nm = state.current_a * kt
    state.mos_temp_c = float(temp_c)
    state.rotor_temp_c = float(temp_c)
    state.online = True
    state.has_fault = temp_c >= 75
    state.fault_text = f"电机温度偏高 ({temp_c}℃)" if state.has_fault else "正常"
    state.state_text = "运行中" if state.enabled else "已失能"
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True


# ---------------------------------------------------------------------------
# 灵足时代 RobStride / 小米 CyberGear 协议（对齐 JustFrame）
# ---------------------------------------------------------------------------

def rs_make_ext_id(comm_type: int, data2: int, target_id: int) -> int:
    return ((comm_type & 0x1F) << 24) | ((data2 & 0xFFFF) << 8) | (target_id & 0xFF)


def rs_make_enable(cfg: MotorConfig) -> CANFrame:
    if cfg.proto_variant == "mit":
        return CANFrame(can_id=cfg.tx_id & 0x7F, data=b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF\xFC", direction="TX")
    return CANFrame(can_id=rs_make_ext_id(0x03, cfg.master_id, cfg.tx_id), data=bytes(8), is_ext=True, direction="TX")


def rs_make_disable(cfg: MotorConfig, clear_fault: bool = False) -> CANFrame:
    if cfg.proto_variant == "mit":
        tail = 0xFB if clear_fault else 0xFD
        return CANFrame(can_id=cfg.tx_id & 0x7F, data=bytes((0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, tail)), direction="TX")
    return CANFrame(
        can_id=rs_make_ext_id(0x04, cfg.master_id, cfg.tx_id),
        data=bytes((1 if clear_fault else 0, 0, 0, 0, 0, 0, 0, 0)),
        is_ext=True,
        direction="TX",
    )


def rs_make_set_zero(cfg: MotorConfig) -> CANFrame:
    if cfg.proto_variant == "mit":
        return CANFrame(can_id=cfg.tx_id & 0x7F, data=b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF\xFE", direction="TX")
    return CANFrame(
        can_id=rs_make_ext_id(0x06, cfg.master_id, cfg.tx_id),
        data=bytes((1, 0, 0, 0, 0, 0, 0, 0)),
        is_ext=True,
        direction="TX",
    )


def rs_pack_motion(cfg: MotorConfig, pos: float, vel: float, kp: float, kd: float, torque: float) -> CANFrame:
    lim = cfg.limits
    sign = -1.0 if cfg.reverse else 1.0
    raw_pos = sign * pos + cfg.zero_offset_rad
    raw_vel = sign * vel
    raw_tau = sign * torque
    if cfg.proto_variant == "mit":
        p_u = float_to_uint(raw_pos, -lim.pos_max_rad, lim.pos_max_rad, 16)
        v_u = float_to_uint(raw_vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12)
        kp_u = float_to_uint(kp, 0.0, lim.kp_max, 12)
        kd_u = float_to_uint(kd, 0.0, lim.kd_max, 12)
        t_u = float_to_uint(raw_tau, -lim.torque_max_nm, lim.torque_max_nm, 12)
        data = bytes((
            (p_u >> 8) & 0xFF,
            p_u & 0xFF,
            (v_u >> 4) & 0xFF,
            ((v_u & 0x0F) << 4) | ((kp_u >> 8) & 0x0F),
            kp_u & 0xFF,
            (kd_u >> 4) & 0xFF,
            ((kd_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F),
            t_u & 0xFF,
        ))
        return CANFrame(can_id=cfg.tx_id & 0x7F, data=data, is_ext=False, direction="TX")

    t_u = float_to_uint(raw_tau, -lim.torque_max_nm, lim.torque_max_nm, 16)
    p_u = float_to_uint(raw_pos, -lim.pos_max_rad, lim.pos_max_rad, 16)
    v_u = float_to_uint(raw_vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 16)
    kp_u = float_to_uint(kp, 0.0, lim.kp_max, 16)
    kd_u = float_to_uint(kd, 0.0, lim.kd_max, 16)
    data = struct.pack(">HHHH", p_u, v_u, kp_u, kd_u)
    return CANFrame(can_id=rs_make_ext_id(0x01, t_u, cfg.tx_id), data=data, is_ext=True, direction="TX")


def rs_make_param_read(cfg: MotorConfig, index: int) -> CANFrame:
    data = struct.pack("<H6x", index)
    return CANFrame(can_id=rs_make_ext_id(0x11, cfg.master_id, cfg.tx_id), data=data, is_ext=True, direction="TX")


def rs_make_param_write(cfg: MotorConfig, index: int, value: float | int, value_type: str) -> CANFrame:
    if value_type == "uint8":
        data = struct.pack("<HBB B3x", index, 0, 0, int(value) & 0xFF)
    else:
        data = struct.pack("<HBBf", index, 0, 0, float(value))
    return CANFrame(can_id=rs_make_ext_id(0x12, cfg.master_id, cfg.tx_id), data=data, is_ext=True, direction="TX")


def rs_make_param_save(cfg: MotorConfig) -> CANFrame:
    return CANFrame(
        can_id=rs_make_ext_id(0x16, cfg.master_id, cfg.tx_id),
        data=bytes((1, 2, 3, 4, 5, 6, 7, 8)),
        is_ext=True,
        direction="TX",
    )


def rs_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> tuple[bool, tuple[int, bytes] | None]:
    lim = cfg.limits
    sign = -1.0 if cfg.reverse else 1.0
    if cfg.proto_variant == "mit":
        if frame.is_ext or (frame.can_id & 0xFF) != cfg.master_id or len(frame.data) < 8:
            return False, None
        if frame.data[0] != cfg.tx_id:
            return False, None
        d = frame.data
        p_u = (d[1] << 8) | d[2]
        v_u = (d[3] << 4) | (d[4] >> 4)
        t_u = ((d[4] & 0x0F) << 8) | d[5]
        tp_u = (d[6] << 8) | d[7]
        raw_pos = uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16)
        state.raw_pos_rad = raw_pos
        state.pos_rad = sign * (raw_pos - cfg.zero_offset_rad)
        state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12)
        state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12)
        state.mos_temp_c = tp_u * 0.1
        state.rotor_temp_c = state.mos_temp_c
        state.online = True
        state.rx_count += 1
        state.last_rx_time = time.time()
        return True, None

    if not frame.is_ext or len(frame.data) < 8:
        return False, None
    motor_id = (frame.can_id >> 8) & 0xFF
    if motor_id != cfg.tx_id:
        return False, None
    comm_type = (frame.can_id >> 24) & 0x1F
    if comm_type == 0x11:
        idx = struct.unpack_from("<H", frame.data, 0)[0]
        return False, (idx, frame.data[4:8])
    if comm_type != 0x02:
        return False, None

    p_u, v_u, t_u, tp_u = struct.unpack(">HHHH", frame.data[:8])
    raw_pos = uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16)
    state.raw_pos_rad = raw_pos
    state.pos_rad = sign * (raw_pos - cfg.zero_offset_rad)
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 16)
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 16)
    state.mos_temp_c = tp_u * 0.1
    state.rotor_temp_c = state.mos_temp_c
    fault_bits = (frame.can_id >> 16) & 0x3F
    pattern = (frame.can_id >> 22) & 0x03
    state.state_code = pattern
    state.enabled = pattern == 2
    state.has_fault = fault_bits != 0
    state.fault_text = decode_robstride_faults(fault_bits)
    state.state_text = "运行中" if pattern == 2 else ("标定中" if pattern == 1 else "已失能")
    state.online = True
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True, None


# ---------------------------------------------------------------------------
# 瓴控 LK / 本末 BM / 海泰 HT04 协议
# ---------------------------------------------------------------------------

def lk_make_enable(cfg: MotorConfig) -> CANFrame:
    return CANFrame(can_id=0x140 + cfg.tx_id, data=bytes((0x88, 0, 0, 0, 0, 0, 0, 0)), direction="TX")


def lk_make_disable(cfg: MotorConfig) -> CANFrame:
    return CANFrame(can_id=0x140 + cfg.tx_id, data=bytes((0x80, 0, 0, 0, 0, 0, 0, 0)), direction="TX")


def lk_make_torque_current(cfg: MotorConfig, current_a: float) -> CANFrame:
    sign = -1.0 if cfg.reverse else 1.0
    iq_scale = cfg.limits.torque_max_nm if cfg.limits.torque_max_nm > 0 else 33.0
    iq_raw = int(round(clamp((sign * current_a / iq_scale) * 2048.0, -2000.0, 2000.0)))
    data = struct.pack("<BBBBhBB", 0xA1, 0, 0, 0, iq_raw, 0, 0)
    return CANFrame(can_id=0x140 + cfg.tx_id, data=data, direction="TX")


def lk_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> bool:
    if frame.is_ext or frame.can_id != (0x140 + cfg.tx_id) or len(frame.data) < 8:
        return False
    cmd = frame.data[0]
    if cmd not in (0x9C, 0xA1, 0xA2, 0xA4):
        return False
    temp_c = struct.unpack_from("<b", frame.data, 1)[0]
    iq, spd_dps, ecd = struct.unpack_from("<hhH", frame.data, 2)
    if state.rx_count > 0:
        diff = ecd - state.raw_ecd
        if diff < -32768:
            state.rounds += 1
        elif diff > 32768:
            state.rounds -= 1
    state.raw_ecd = ecd
    sign = -1.0 if cfg.reverse else 1.0
    iq_scale = cfg.limits.torque_max_nm if cfg.limits.torque_max_nm > 0 else 33.0
    raw_pos = sign * (state.rounds * TWO_PI + (ecd / 65536.0) * TWO_PI)
    state.raw_pos_rad = raw_pos
    state.pos_rad = raw_pos - cfg.zero_offset_rad
    state.vel_rad_s = sign * spd_dps * DEG_TO_RAD
    state.current_a = sign * (iq / 2048.0) * iq_scale
    state.torque_nm = state.current_a * 0.32
    state.mos_temp_c = float(temp_c)
    state.rotor_temp_c = float(temp_c)
    state.online = True
    state.state_text = "运行中" if state.enabled else "已失能"
    state.fault_text = "正常"
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True


def bm_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> bool:
    if frame.is_ext or frame.can_id != (0x96 + cfg.tx_id) or len(frame.data) < 8:
        return False
    rpm_x10, cur_raw, ecd, fault, mode = struct.unpack(">hhHBB", frame.data[:8])
    if state.rx_count > 0:
        diff = ecd - state.raw_ecd
        if diff < -16384:
            state.rounds += 1
        elif diff > 16384:
            state.rounds -= 1
    state.raw_ecd = ecd
    sign = -1.0 if cfg.reverse else 1.0
    raw_pos = sign * (state.rounds * TWO_PI + (ecd / 32768.0) * TWO_PI)
    state.raw_pos_rad = raw_pos
    state.pos_rad = raw_pos - cfg.zero_offset_rad
    state.vel_rad_s = sign * (rpm_x10 * 0.1) * RPM_TO_RAD_S
    state.current_a = sign * (cur_raw / 32767.0) * 55.0
    state.torque_nm = state.current_a * 0.25
    state.state_code = mode
    state.enabled = mode != 0x09
    state.has_fault = fault != 0
    state.fault_text = "正常" if fault == 0 else f"故障码 0x{fault:02X}"
    state.state_text = "运行中" if state.enabled else "已失能"
    state.online = True
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True


def ht04_parse_feedback(cfg: MotorConfig, state: MotorState, frame: CANFrame) -> bool:
    if frame.is_ext or frame.can_id != cfg.rx_id or len(frame.data) < 6:
        return False
    d = frame.data
    if d[0] != (cfg.tx_id & 0xFF):
        return False
    p_u = (d[1] << 8) | d[2]
    v_u = (d[3] << 4) | (d[4] >> 4)
    t_u = ((d[4] & 0x0F) << 8) | d[5]
    sign = -1.0 if cfg.reverse else 1.0
    lim = cfg.limits
    raw_pos = sign * uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16)
    state.raw_pos_rad = raw_pos
    state.pos_rad = raw_pos - cfg.zero_offset_rad
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12)
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12)
    state.online = True
    state.state_text = "运行中" if state.enabled else "已失能"
    state.fault_text = "正常"
    state.rx_count += 1
    state.last_rx_time = time.time()
    return True


# ---------------------------------------------------------------------------
# 面向 CAN 分析仪的中文人话报文注释
# ---------------------------------------------------------------------------

def describe_can_frame(frame: CANFrame) -> str:
    """将常见电机 CAN 帧翻译为简明中文说明，方便非电控同学读懂总线。"""
    cid = frame.can_id
    d = frame.data
    if frame.is_ext:
        ctype = (cid >> 24) & 0x1F
        mid = cid & 0xFF
        names = {
            0x00: "读设备ID",
            0x01: "运控MIT",
            0x02: "状态反馈",
            0x03: "使能",
            0x04: "停止/失能",
            0x06: "设机械零点",
            0x07: "改CAN ID",
            0x11: "读参数",
            0x12: "写参数",
            0x16: "保存参数",
        }
        return f"灵足/小米 {names.get(ctype, f'Type 0x{ctype:02X}')} (ID=0x{mid:02X})"

    if cid == 0x7FF and len(d) >= 4:
        target = d[0] | (d[1] << 8)
        op_map = {0x33: "读寄存器", 0x55: "写寄存器", 0xAA: "存入Flash"}
        return f"达妙参数 {op_map.get(d[2], hex(d[2]))} ID=0x{target:02X} RID=0x{d[3]:02X}"

    if len(d) == 8 and d[:7] == b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF":
        cmd_map = {0xFC: "使能", 0xFD: "失能", 0xFE: "保存零点", 0xFB: "清除故障"}
        return f"MIT/达妙 {cmd_map.get(d[7], hex(d[7]))} (ID=0x{cid:03X})"

    if cid in (0x200, 0x1FF, 0x2FF, 0x1FE, 0x2FE):
        return f"大疆合帧控制 (0x{cid:03X})"
    if 0x201 <= cid <= 0x20B:
        return f"大疆电机反馈 (#{cid - 0x200})"
    if 0x141 <= cid <= 0x160:
        return f"瓴控电机 #{cid - 0x140}"
    if 0x97 <= cid <= 0x9E:
        return f"本末轮毂电机 #{cid - 0x96}"
    if cid == 0x105:
        return "本末电机模式设置"
    if cid in (0x32, 0x33):
        return "本末电机合帧控制"
    return ""


def build_control_frame_for_motor(
    cfg: MotorConfig,
    state: MotorState,
    cmd: ControlCommand,
    safety_scale: float = 1.0,
) -> list[CANFrame]:
    """根据统一控制命令构建单电机下发帧（大疆/本末合帧由 Manager 聚合，此处返回单机协议帧）。"""
    max_vel = cfg.limits.safe_vel_rad_s * safety_scale
    max_tau = cfg.limits.safe_torque_nm * safety_scale

    if cfg.brand == MotorBrand.DM:
        if cmd.mode == ControlMode.POSITION:
            v_lim = clamp(cmd.vel_limit_rad_s, 0.2, max_vel)
            return [dm_pack_pos_vel(cfg, cmd.target_pos_rad, v_lim)]
        if cmd.mode == ControlMode.VELOCITY:
            v = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
            return [dm_pack_vel(cfg, v)]
        if cmd.mode == ControlMode.PVT:
            v_lim = clamp(cmd.vel_limit_rad_s, 0.2, max_vel)
            return [dm_pack_pvt(cfg, cmd.target_pos_rad, v_lim, clamp(cmd.current_limit_ratio, 0.05, 1.0))]
        if cmd.mode == ControlMode.TORQUE:
            tau = clamp(cmd.target_torque_nm, -max_tau, max_tau)
            return [dm_pack_mit(cfg, 0.0, 0.0, 0.0, 0.0, tau)]
        # MIT 模式（同时作为通用安全限幅入口）
        tau = clamp(cmd.target_torque_nm, -max_tau, max_tau)
        vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
        return [dm_pack_mit(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)]

    if cfg.brand in (MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
        if cmd.mode == ControlMode.POSITION:
            # 统一使用运控 MIT 实现平滑可控的零门槛位置跟随，避免反复切寄存器模式
            return [rs_pack_motion(cfg, cmd.target_pos_rad, 0.0, max(cmd.kp, 15.0), max(cmd.kd, 1.2), 0.0)]
        if cmd.mode == ControlMode.VELOCITY:
            vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
            return [rs_pack_motion(cfg, 0.0, vel, 0.0, max(cmd.kd, 1.5), 0.0)]
        if cmd.mode == ControlMode.TORQUE:
            tau = clamp(cmd.target_torque_nm, -max_tau, max_tau)
            return [rs_pack_motion(cfg, 0.0, 0.0, 0.0, 0.0, tau)]
        tau = clamp(cmd.target_torque_nm, -max_tau, max_tau)
        vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
        return [rs_pack_motion(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)]

    if cfg.brand == MotorBrand.HT04:
        tau = clamp(cmd.target_torque_nm, -max_tau, max_tau)
        vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
        if cmd.mode == ControlMode.POSITION:
            return [dm_pack_mit(cfg, cmd.target_pos_rad, 0.0, max(cmd.kp, 10.0), max(cmd.kd, 0.8), 0.0)]
        if cmd.mode == ControlMode.VELOCITY:
            return [dm_pack_mit(cfg, 0.0, vel, 0.0, max(cmd.kd, 1.0), 0.0)]
        if cmd.mode == ControlMode.TORQUE:
            return [dm_pack_mit(cfg, 0.0, 0.0, 0.0, 0.0, tau)]
        return [dm_pack_mit(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)]

    if cfg.brand == MotorBrand.LK:
        cur_a = compute_soft_closed_loop_current(cfg, state, cmd, max_vel, max_tau)
        return [lk_make_torque_current(cfg, cur_a)]

    return []


def compute_soft_closed_loop_current(
    cfg: MotorConfig,
    state: MotorState,
    cmd: ControlCommand,
    max_vel: float,
    max_cur_a: float,
) -> float:
    """为大疆/瓴控等纯电流/转矩协议电机提供上位机软速度/位置闭环，让新手可直接给定角度或转速。"""
    if cmd.mode == ControlMode.TORQUE:
        return clamp(cmd.target_torque_nm, -max_cur_a, max_cur_a)
    if cmd.mode == ControlMode.VELOCITY:
        v_ref = clamp(cmd.target_vel_rad_s, -max_vel, max_vel)
        err = v_ref - state.vel_rad_s
        return clamp(err * max(0.3, cmd.kd * 0.6), -max_cur_a, max_cur_a)
    if cmd.mode == ControlMode.POSITION:
        pos_err = cmd.target_pos_rad - state.pos_rad
        v_ref = clamp(pos_err * max(1.5, cmd.kp * 0.35), -min(cmd.vel_limit_rad_s, max_vel), min(cmd.vel_limit_rad_s, max_vel))
        vel_err = v_ref - state.vel_rad_s
        return clamp(vel_err * max(0.35, cmd.kd * 0.6), -max_cur_a, max_cur_a)
    # MIT 兼容：kp*(p-p_cur) + kd*(v-v_cur) + t_ff
    out = cmd.kp * (cmd.target_pos_rad - state.pos_rad) * 0.1 + cmd.kd * (cmd.target_vel_rad_s - state.vel_rad_s) * 0.5 + cmd.target_torque_nm
    return clamp(out, -max_cur_a, max_cur_a)
