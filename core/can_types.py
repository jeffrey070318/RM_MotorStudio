"""CAN 帧、适配器类型与电机统一状态快照定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import time


class AdapterKind(str, Enum):
    """支持的 USB 转 CAN 后端类型。"""

    SIMULATOR = "simulator"
    DAMIAO_USB2CAN = "damiao_usb2can"
    SLCAN = "slcan"
    GS_USB = "gs_usb"


class MotorBrand(str, Enum):
    """支持的 CAN 电机品牌协议族。"""

    DM = "DM"
    DJI = "DJI"
    ROBSTRIDE = "RobStride"
    CYBERGEAR = "CyberGear"
    LK = "LK"
    BM = "BM"
    HT04 = "HT04"


class ControlMode(str, Enum):
    """面向界面与协议层的统一控制模式。"""

    IDLE = "idle"
    POSITION = "position"
    VELOCITY = "velocity"
    TORQUE = "torque"
    MIT = "mit"
    PVT = "pvt"


@dataclass(slots=True)
class CANFrame:
    """单帧 CAN 报文（标准 11 位或扩展 29 位）。"""

    can_id: int
    data: bytes
    is_ext: bool = False
    is_rtr: bool = False
    direction: str = "RX"  # "TX" 或 "RX"
    timestamp: float = field(default_factory=time.time)
    note: str = ""


@dataclass(slots=True)
class MotorLimits:
    """协议映射量程（SI 单位：rad、rad/s、N·m）与安全运行上限。"""

    pos_max_rad: float = 12.5
    vel_max_rad_s: float = 30.0
    torque_max_nm: float = 10.0
    kp_max: float = 500.0
    kd_max: float = 5.0
    safe_vel_rad_s: float = 6.0
    safe_torque_nm: float = 3.0


@dataclass(slots=True)
class MotorConfig:
    """单个被控电机实例的静态与运行配置。"""

    uid: str
    name: str
    brand: MotorBrand
    model: str
    tx_id: int
    rx_id: int
    master_id: int = 0xFD
    proto_variant: str = "default"  # 例如 RobStride: private / mit; DJI: m3508 / m2006 / gm6020_volt / gm6020_curr
    gear_ratio: float = 1.0
    reverse: bool = False
    zero_offset_rad: float = 0.0
    limits: MotorLimits = field(default_factory=MotorLimits)


@dataclass(slots=True)
class MotorState:
    """单个电机的实时遥测状态快照（物理量统一使用 SI 单位）。"""

    online: bool = False
    enabled: bool = False
    pos_rad: float = 0.0
    raw_pos_rad: float = 0.0
    vel_rad_s: float = 0.0
    torque_nm: float = 0.0
    current_a: float = 0.0
    mos_temp_c: float = 0.0
    rotor_temp_c: float = 0.0
    vbus_v: float = 0.0
    raw_ecd: int = 0
    rounds: int = 0
    state_code: int = 0
    state_text: str = "未连接"
    fault_text: str = "正常"
    has_fault: bool = False
    rx_count: int = 0
    last_rx_time: float = 0.0


@dataclass(slots=True)
class ControlCommand:
    """发往单个电机的控制目标（SI 单位）。"""

    mode: ControlMode = ControlMode.IDLE
    target_pos_rad: float = 0.0
    target_vel_rad_s: float = 0.0
    target_torque_nm: float = 0.0
    kp: float = 10.0
    kd: float = 1.0
    vel_limit_rad_s: float = 3.0
    torque_limit_nm: float = 3.0
    current_limit_ratio: float = 0.3  # DM PVT 电流标幺限幅 [0..1]


CAN_BAUDRATES = (1000000, 500000, 250000, 125000)

# 达妙 USB2CAN 协议定义的波特率索引映射（源自 USB 转CAN 帧格式.xlsx）
DM_USB2CAN_BAUD_INDEX: dict[int, int] = {
    1000000: 0,
    800000: 1,
    666000: 2,
    500000: 3,
    400000: 4,
    250000: 5,
    200000: 6,
    125000: 7,
    100000: 8,
}

# SLCAN 标准波特率命令映射
SLCAN_BAUD_CMD: dict[int, bytes] = {
    1000000: b"S8\r",
    500000: b"S6\r",
    250000: b"S5\r",
    125000: b"S4\r",
}
