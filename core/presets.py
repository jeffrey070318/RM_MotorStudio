"""多品牌 CAN 电机型号预设库（核对 RMproject 与官方说明书默认参数）。"""

from __future__ import annotations

from dataclasses import dataclass

from core.can_types import MotorBrand, MotorConfig, MotorLimits


@dataclass(frozen=True, slots=True)
class MotorPreset:
    """面向零门槛用户的型号预设，一键带入量程、减速比与安全限幅。"""

    key: str
    label: str
    brand: MotorBrand
    model: str
    proto_variant: str
    default_tx_id: int
    default_rx_id: int
    default_master_id: int
    gear_ratio: float
    limits: MotorLimits
    summary: str


MOTOR_PRESETS: tuple[MotorPreset, ...] = (
    # ---------------- 达妙 DM 全系（对齐 cmjang/DM_Control_Python 官方 Limit_Param） ----------------
    MotorPreset(
        key="dm_4310",
        label="达妙 DM-J4310-2EC (24V)",
        brand=MotorBrand.DM,
        model="DM-J4310",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 30.0, 10.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=2.5),
        summary="官方默认 PMAX=12.5 / VMAX=30 / TMAX=10（24V）",
    ),
    MotorPreset(
        key="dm_4310_48v",
        label="达妙 DM-J4310-2EC (48V)",
        brand=MotorBrand.DM,
        model="DM-J4310-48V",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 50.0, 10.0, 500.0, 5.0, safe_vel_rad_s=6.0, safe_torque_nm=2.5),
        summary="官方默认 PMAX=12.5 / VMAX=50 / TMAX=10（48V）",
    ),
    MotorPreset(
        key="dm_4340",
        label="达妙 DM-J4340-2EC (24V)",
        brand=MotorBrand.DM,
        model="DM-J4340",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 8.0, 28.0, 500.0, 5.0, safe_vel_rad_s=3.0, safe_torque_nm=5.0),
        summary="官方默认 PMAX=12.5 / VMAX=8 / TMAX=28（24V）",
    ),
    MotorPreset(
        key="dm_4340_48v",
        label="达妙 DM-J4340-2EC (48V)",
        brand=MotorBrand.DM,
        model="DM-J4340-48V",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 10.0, 28.0, 500.0, 5.0, safe_vel_rad_s=3.5, safe_torque_nm=5.0),
        summary="官方默认 PMAX=12.5 / VMAX=10 / TMAX=28（48V）",
    ),
    MotorPreset(
        key="dm_6006",
        label="达妙 DM-J6006-2EC",
        brand=MotorBrand.DM,
        model="DM-J6006",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 20.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=4.0),
        summary="官方默认 PMAX=12.5 / VMAX=45 / TMAX=20",
    ),
    MotorPreset(
        key="dm_8006",
        label="达妙 DM-J8006-2EC",
        brand=MotorBrand.DM,
        model="DM-J8006",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 40.0, 500.0, 5.0, safe_vel_rad_s=4.0, safe_torque_nm=6.0),
        summary="官方默认 PMAX=12.5 / VMAX=45 / TMAX=40",
    ),
    MotorPreset(
        key="dm_8009",
        label="达妙 DM-J8009 / J8009P",
        brand=MotorBrand.DM,
        model="DM-J8009",
        proto_variant="mit",
        default_tx_id=0x02,
        default_rx_id=0x12,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 54.0, 500.0, 5.0, safe_vel_rad_s=4.0, safe_torque_nm=6.0),
        summary="官方默认 PMAX=12.5 / VMAX=45 / TMAX=54",
    ),
    MotorPreset(
        key="dm_10010l",
        label="达妙 DM-J10010L-2EC",
        brand=MotorBrand.DM,
        model="DM-J10010L",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 25.0, 200.0, 500.0, 5.0, safe_vel_rad_s=2.5, safe_torque_nm=12.0),
        summary="官方默认 PMAX=12.5 / VMAX=25 / TMAX=200（高力矩，默认保守限幅）",
    ),
    MotorPreset(
        key="dm_10010",
        label="达妙 DM-J10010-2EC",
        brand=MotorBrand.DM,
        model="DM-J10010",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 20.0, 200.0, 500.0, 5.0, safe_vel_rad_s=2.0, safe_torque_nm=12.0),
        summary="官方默认 PMAX=12.5 / VMAX=20 / TMAX=200（高力矩，默认保守限幅）",
    ),
    MotorPreset(
        key="dm_h3510",
        label="达妙 DM-H3510",
        brand=MotorBrand.DM,
        model="DM-H3510",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 280.0, 1.0, 500.0, 5.0, safe_vel_rad_s=15.0, safe_torque_nm=0.5),
        summary="官方默认 PMAX=12.5 / VMAX=280 / TMAX=1（高速直驱）",
    ),
    MotorPreset(
        key="dm_h6215",
        label="达妙 DM-H6215",
        brand=MotorBrand.DM,
        model="DM-H6215",
        proto_variant="mit",
        default_tx_id=0x04,
        default_rx_id=0x14,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 10.0, 500.0, 5.0, safe_vel_rad_s=8.0, safe_torque_nm=1.5),
        summary="官方默认 PMAX=12.5 / VMAX=45 / TMAX=10（轮毂直驱）",
    ),
    MotorPreset(
        key="dm_g6220",
        label="达妙 DM-G6220",
        brand=MotorBrand.DM,
        model="DM-G6220",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x11,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 10.0, 500.0, 5.0, safe_vel_rad_s=6.0, safe_torque_nm=2.5),
        summary="官方默认 PMAX=12.5 / VMAX=45 / TMAX=10（云台/关节直驱）",
    ),
    MotorPreset(
        key="dm_6248p",
        label="达妙 DM-J6248P-2EC",
        brand=MotorBrand.DM,
        model="DM-J6248P",
        proto_variant="mit",
        default_tx_id=0x03,
        default_rx_id=0x13,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 45.0, 18.0, 500.0, 5.0, safe_vel_rad_s=3.0, safe_torque_nm=8.0),
        summary="峰值 97 N·m，说明书默认量程 PMAX=12.5 / VMAX=45 / TMAX=18",
    ),
    # ---------------- 大疆 DJI 系列 ----------------
    MotorPreset(
        key="dji_m3508",
        label="大疆 M3508 + C620 (19:1)",
        brand=MotorBrand.DJI,
        model="M3508",
        proto_variant="m3508",
        default_tx_id=1,
        default_rx_id=0x201,
        default_master_id=0x00,
        gear_ratio=19.2032,
        limits=MotorLimits(100.0, 25.0, 20.0, 100.0, 10.0, safe_vel_rad_s=6.0, safe_torque_nm=3.0),
        summary="电调 ID 1~8（反馈 0x201~0x208），支持上位机软速度/位置闭环",
    ),
    MotorPreset(
        key="dji_m2006",
        label="大疆 M2006 + C610 (36:1)",
        brand=MotorBrand.DJI,
        model="M2006",
        proto_variant="m2006",
        default_tx_id=2,
        default_rx_id=0x202,
        default_master_id=0x00,
        gear_ratio=36.0,
        limits=MotorLimits(100.0, 20.0, 10.0, 100.0, 10.0, safe_vel_rad_s=5.0, safe_torque_nm=2.0),
        summary="电调 ID 1~8（反馈 0x201~0x208），最大电流 ±10 A",
    ),
    MotorPreset(
        key="dji_gm6020_curr",
        label="大疆 GM6020 (电流模式)",
        brand=MotorBrand.DJI,
        model="GM6020",
        proto_variant="gm6020_curr",
        default_tx_id=1,
        default_rx_id=0x205,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(100.0, 30.0, 3.0, 100.0, 10.0, safe_vel_rad_s=6.0, safe_torque_nm=1.2),
        summary="拨码 ID 1~7（反馈 0x205~0x20B），电流指令 0x1FE/0x2FE，±3 A",
    ),
    MotorPreset(
        key="dji_gm6020_volt",
        label="大疆 GM6020 (电压模式)",
        brand=MotorBrand.DJI,
        model="GM6020-V",
        proto_variant="gm6020_volt",
        default_tx_id=1,
        default_rx_id=0x205,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(100.0, 30.0, 25000.0, 100.0, 10.0, safe_vel_rad_s=6.0, safe_torque_nm=8000.0),
        summary="旧固件兼容电压模式（0x1FF/0x2FF），原始值 ±25000",
    ),
    # ---------------- 灵足时代 RobStride ----------------
    MotorPreset(
        key="rs_01",
        label="灵足时代 RS01 / RS02 (私有扩展帧)",
        brand=MotorBrand.ROBSTRIDE,
        model="RS01",
        proto_variant="private",
        default_tx_id=0x7F,
        default_rx_id=0x7F,
        default_master_id=0xFD,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 44.0, 17.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=3.0),
        summary="出厂默认 ID 127(0x7F)，29 位扩展帧，峰值 17 N·m",
    ),
    MotorPreset(
        key="rs_03",
        label="灵足时代 RS03 (私有扩展帧)",
        brand=MotorBrand.ROBSTRIDE,
        model="RS03",
        proto_variant="private",
        default_tx_id=0x7F,
        default_rx_id=0x7F,
        default_master_id=0xFD,
        gear_ratio=1.0,
        limits=MotorLimits(12.57, 20.0, 60.0, 5000.0, 100.0, safe_vel_rad_s=3.0, safe_torque_nm=8.0),
        summary="峰值 60 N·m，Kp 上限 5000",
    ),
    MotorPreset(
        key="rs_04",
        label="灵足时代 RS04 (私有扩展帧)",
        brand=MotorBrand.ROBSTRIDE,
        model="RS04",
        proto_variant="private",
        default_tx_id=0x7F,
        default_rx_id=0x7F,
        default_master_id=0xFD,
        gear_ratio=1.0,
        limits=MotorLimits(12.57, 15.0, 120.0, 5000.0, 100.0, safe_vel_rad_s=2.0, safe_torque_nm=10.0),
        summary="峰值 120 N·m，默认保守安全限矩",
    ),
    MotorPreset(
        key="rs_01_mit",
        label="灵足时代 RS01 (MIT 标准帧)",
        brand=MotorBrand.ROBSTRIDE,
        model="RS01-MIT",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0xFD,
        default_master_id=0xFD,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 44.0, 17.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=3.0),
        summary="已切换至 MIT 11 位标准帧协议的灵足电机",
    ),
    # ---------------- 小米 CyberGear ----------------
    MotorPreset(
        key="cybergear",
        label="小米 CyberGear",
        brand=MotorBrand.CYBERGEAR,
        model="CyberGear",
        proto_variant="private",
        default_tx_id=0x7F,
        default_rx_id=0x7F,
        default_master_id=0xFD,
        gear_ratio=1.0,
        limits=MotorLimits(12.5, 30.0, 12.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=2.5),
        summary="出厂 ID 127(0x7F)，29 位扩展帧，±12 N·m",
    ),
    # ---------------- 瓴控 LK ----------------
    MotorPreset(
        key="lk_mf9025",
        label="瓴控 LK MF9025 / MG",
        brand=MotorBrand.LK,
        model="MF9025",
        proto_variant="mf9025",
        default_tx_id=1,
        default_rx_id=0x141,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(100.0, 30.0, 33.0, 100.0, 10.0, safe_vel_rad_s=6.0, safe_torque_nm=4.0),
        summary="CAN ID = 0x140 + 电机编号(1~32)，支持转矩与上位机软闭环",
    ),
    # ---------------- 本末 BM ----------------
    MotorPreset(
        key="bm_m1502d",
        label="本末科技 M1502D",
        brand=MotorBrand.BM,
        model="M1502D",
        proto_variant="m1502d",
        default_tx_id=1,
        default_rx_id=0x97,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(100.0, 30.0, 55.0, 100.0, 10.0, safe_vel_rad_s=8.0, safe_torque_nm=5.0),
        summary="ID 1~8（反馈 0x96+ID，控制 0x32/0x33，模式 0x105）",
    ),
    # ---------------- 海泰 HT04 ----------------
    MotorPreset(
        key="ht04",
        label="海泰机电 HT04",
        brand=MotorBrand.HT04,
        model="HT04",
        proto_variant="mit",
        default_tx_id=0x01,
        default_rx_id=0x00,
        default_master_id=0x00,
        gear_ratio=1.0,
        limits=MotorLimits(95.5, 45.0, 18.0, 500.0, 5.0, safe_vel_rad_s=5.0, safe_torque_nm=3.0),
        summary="标准 MIT 协议（0xFC 使能 / 0xFD 失能 / 0xFE 标零）",
    ),
)

PRESET_BY_KEY: dict[str, MotorPreset] = {p.key: p for p in MOTOR_PRESETS}


def make_config_from_preset(
    preset_key: str,
    uid: str,
    name: str | None = None,
    tx_id: int | None = None,
    rx_id: int | None = None,
    master_id: int | None = None,
) -> MotorConfig:
    """按预设键创建电机配置，并自动推算对应品牌的收发 CAN ID。"""
    preset = PRESET_BY_KEY[preset_key]
    resolved_tx = preset.default_tx_id if tx_id is None else tx_id
    if rx_id is not None:
        resolved_rx = rx_id
    elif preset.brand == MotorBrand.DJI:
        base = 0x205 if preset.proto_variant.startswith("gm6020") else 0x201
        resolved_rx = base + max(0, resolved_tx - 1)
    elif preset.brand == MotorBrand.LK:
        resolved_rx = 0x140 + resolved_tx
    elif preset.brand == MotorBrand.BM:
        resolved_rx = 0x96 + resolved_tx
    elif preset.brand == MotorBrand.DM:
        resolved_rx = preset.default_rx_id if tx_id is None else (0x10 + (resolved_tx & 0x0F))
    else:
        resolved_rx = resolved_tx if preset.proto_variant == "private" else preset.default_rx_id

    return MotorConfig(
        uid=uid,
        name=name or f"{preset.model} #{resolved_tx}",
        brand=preset.brand,
        model=preset.model,
        tx_id=resolved_tx,
        rx_id=resolved_rx,
        master_id=preset.default_master_id if master_id is None else master_id,
        proto_variant=preset.proto_variant,
        gear_ratio=preset.gear_ratio,
        limits=MotorLimits(
            pos_max_rad=preset.limits.pos_max_rad,
            vel_max_rad_s=preset.limits.vel_max_rad_s,
            torque_max_nm=preset.limits.torque_max_nm,
            kp_max=preset.limits.kp_max,
            kd_max=preset.limits.kd_max,
            safe_vel_rad_s=preset.limits.safe_vel_rad_s,
            safe_torque_nm=preset.limits.safe_torque_nm,
        ),
    )
