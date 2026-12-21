//! CAN 帧、适配器类型与电机统一状态快照定义（SI 单位：rad、rad/s、N·m）。

use serde::{Deserialize, Serialize};
use std::time::{SystemTime, UNIX_EPOCH};

/// 当前 UNIX 时间戳（秒）。
pub fn now_secs() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// 支持的 USB 转 CAN 后端类型。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum AdapterKind {
    #[serde(rename = "simulator")]
    Simulator,
    #[serde(rename = "damiao_usb2can")]
    DamiaoUsb2Can,
    #[serde(rename = "slcan")]
    Slcan,
    #[serde(rename = "gs_usb")]
    GsUsb,
}

/// 支持的 CAN 电机品牌协议族。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum MotorBrand {
    #[serde(rename = "DM")]
    Dm,
    #[serde(rename = "DJI")]
    Dji,
    #[serde(rename = "RobStride")]
    RobStride,
    #[serde(rename = "CyberGear")]
    CyberGear,
    #[serde(rename = "LK")]
    Lk,
    #[serde(rename = "BM")]
    Bm,
    #[serde(rename = "HT04")]
    Ht04,
}

impl MotorBrand {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Dm => "DM",
            Self::Dji => "DJI",
            Self::RobStride => "RobStride",
            Self::CyberGear => "CyberGear",
            Self::Lk => "LK",
            Self::Bm => "BM",
            Self::Ht04 => "HT04",
        }
    }
}

/// 面向界面与协议层的统一控制模式。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum ControlMode {
    #[default]
    Idle,
    Position,
    Velocity,
    Torque,
    Mit,
    Pvt,
}

impl ControlMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Idle => "idle",
            Self::Position => "position",
            Self::Velocity => "velocity",
            Self::Torque => "torque",
            Self::Mit => "mit",
            Self::Pvt => "pvt",
        }
    }
}

/// 单帧 CAN 报文（标准 11 位或扩展 29 位）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CanFrame {
    pub can_id: u32,
    pub data: Vec<u8>,
    pub is_ext: bool,
    pub is_rtr: bool,
    /// "TX" 或 "RX"
    pub direction: String,
    pub timestamp: f64,
    pub note: String,
}

impl CanFrame {
    pub fn tx(can_id: u32, data: Vec<u8>, is_ext: bool) -> Self {
        Self {
            can_id,
            data,
            is_ext,
            is_rtr: false,
            direction: "TX".to_string(),
            timestamp: now_secs(),
            note: String::new(),
        }
    }

    pub fn rx(can_id: u32, data: Vec<u8>, is_ext: bool, is_rtr: bool) -> Self {
        Self {
            can_id,
            data,
            is_ext,
            is_rtr,
            direction: "RX".to_string(),
            timestamp: now_secs(),
            note: String::new(),
        }
    }
}

/// 协议映射量程（SI 单位：rad、rad/s、N·m）与安全运行上限。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MotorLimits {
    pub pos_max_rad: f64,
    pub vel_max_rad_s: f64,
    pub torque_max_nm: f64,
    pub kp_max: f64,
    pub kd_max: f64,
    pub safe_vel_rad_s: f64,
    pub safe_torque_nm: f64,
}

impl Default for MotorLimits {
    fn default() -> Self {
        Self {
            pos_max_rad: 12.5,
            vel_max_rad_s: 30.0,
            torque_max_nm: 10.0,
            kp_max: 500.0,
            kd_max: 5.0,
            safe_vel_rad_s: 6.0,
            safe_torque_nm: 3.0,
        }
    }
}

/// 单个被控电机实例的静态与运行配置。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MotorConfig {
    pub uid: String,
    pub name: String,
    pub brand: MotorBrand,
    pub model: String,
    pub tx_id: u32,
    pub rx_id: u32,
    pub master_id: u32,
    /// 例如 RobStride: private / mit；DJI: m3508 / m2006 / gm6020_volt / gm6020_curr
    pub proto_variant: String,
    pub gear_ratio: f64,
    pub reverse: bool,
    pub zero_offset_rad: f64,
    pub limits: MotorLimits,
}

/// 单个电机的实时遥测状态快照（SI 单位）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MotorState {
    pub online: bool,
    pub enabled: bool,
    pub pos_rad: f64,
    pub raw_pos_rad: f64,
    pub vel_rad_s: f64,
    pub torque_nm: f64,
    pub current_a: f64,
    pub mos_temp_c: f64,
    pub rotor_temp_c: f64,
    pub vbus_v: f64,
    pub raw_ecd: u16,
    pub rounds: i32,
    pub state_code: u8,
    pub state_text: String,
    pub fault_text: String,
    pub has_fault: bool,
    pub rx_count: u64,
    pub last_rx_time: f64,
}

impl Default for MotorState {
    fn default() -> Self {
        Self {
            online: false,
            enabled: false,
            pos_rad: 0.0,
            raw_pos_rad: 0.0,
            vel_rad_s: 0.0,
            torque_nm: 0.0,
            current_a: 0.0,
            mos_temp_c: 0.0,
            rotor_temp_c: 0.0,
            vbus_v: 0.0,
            raw_ecd: 0,
            rounds: 0,
            state_code: 0,
            state_text: "未连接".to_string(),
            fault_text: "正常".to_string(),
            has_fault: false,
            rx_count: 0,
            last_rx_time: 0.0,
        }
    }
}

/// 发往单个电机的控制目标（SI 单位）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ControlCommand {
    pub mode: ControlMode,
    pub target_pos_rad: f64,
    pub target_vel_rad_s: f64,
    pub target_torque_nm: f64,
    pub kp: f64,
    pub kd: f64,
    pub vel_limit_rad_s: f64,
    pub torque_limit_nm: f64,
    /// DM PVT 电流标幺限幅 [0..1]
    pub current_limit_ratio: f64,
}

impl Default for ControlCommand {
    fn default() -> Self {
        Self {
            mode: ControlMode::Idle,
            target_pos_rad: 0.0,
            target_vel_rad_s: 0.0,
            target_torque_nm: 0.0,
            kp: 10.0,
            kd: 1.0,
            vel_limit_rad_s: 3.0,
            torque_limit_nm: 3.0,
            current_limit_ratio: 0.3,
        }
    }
}

pub const CAN_BAUDRATES: [u32; 4] = [1_000_000, 500_000, 250_000, 125_000];

/// 内置实时信号发生器波形类型。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, Default)]
#[serde(rename_all = "snake_case")]
pub enum WaveShape {
    #[default]
    Sine,
    Square,
    Triangle,
}

/// 面向单电机的实时轨迹/激励信号发生器配置（由 Rust 控制线程定频求值）。
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct WaveGenConfig {
    pub enabled: bool,
    pub shape: WaveShape,
    /// 目标模式：Position / Velocity / Torque
    pub mode: ControlMode,
    /// 幅值（SI 单位：rad / rad·s⁻¹ / N·m）
    pub amplitude: f64,
    /// 偏置（SI 单位）
    pub offset: f64,
    /// 频率（Hz，范围 0.05..10.0）
    pub freq_hz: f64,
}

impl Default for WaveGenConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            shape: WaveShape::Sine,
            mode: ControlMode::Position,
            amplitude: 0.5,
            offset: 0.0,
            freq_hz: 0.5,
        }
    }
}

impl WaveGenConfig {
    /// 计算时刻 t（秒）对应的目标物理量。
    pub fn evaluate(&self, t_sec: f64) -> f64 {
        let freq = self.freq_hz.clamp(0.05, 10.0);
        let phase = (t_sec * freq).rem_euclid(1.0);
        let unit = match self.shape {
            WaveShape::Sine => (phase * std::f64::consts::TAU).sin(),
            WaveShape::Square => if phase < 0.5 { 1.0 } else { -1.0 },
            WaveShape::Triangle => {
                if phase < 0.25 {
                    phase * 4.0
                } else if phase < 0.75 {
                    2.0 - phase * 4.0
                } else {
                    phase * 4.0 - 4.0
                }
            }
        };
        self.offset + self.amplitude * unit
    }
}

/// 达妙 USB2CAN 波特率编码索引（默认 0 对应 1 Mbps）。
pub fn dm_usb2can_baud_index(baudrate: u32) -> u8 {
    match baudrate {
        1_000_000 => 0,
        800_000 => 1,
        666_000 => 2,
        500_000 => 3,
        400_000 => 4,
        250_000 => 5,
        200_000 => 6,
        125_000 => 7,
        100_000 => 8,
        _ => 0,
    }
}

/// SLCAN 标准波特率设置命令。
pub fn slcan_baud_cmd(baudrate: u32) -> &'static [u8] {
    match baudrate {
        1_000_000 => b"S8\r",
        500_000 => b"S6\r",
        250_000 => b"S5\r",
        125_000 => b"S4\r",
        _ => b"S8\r",
    }
}
