//! 多品牌 CAN 电机协议编解码器、寄存器字典与中文故障诊断。

use crate::core::can_types::{
    now_secs, CanFrame, ControlCommand, ControlMode, MotorBrand, MotorConfig, MotorState,
};
use serde::{Deserialize, Serialize};
use std::f64::consts::{PI, TAU};

pub const RPM_TO_RAD_S: f64 = TAU / 60.0;
pub const DEG_TO_RAD: f64 = PI / 180.0;

pub fn clamp(value: f64, lo: f64, hi: f64) -> f64 {
    if value < lo {
        lo
    } else if value > hi {
        hi
    } else {
        value
    }
}

pub fn float_to_uint(mut x: f64, x_min: f64, x_max: f64, bits: u32) -> u32 {
    if !x.is_finite() {
        x = 0.0;
    }
    x = clamp(x, x_min, x_max);
    let span = x_max - x_min;
    let max_int = (1u32 << bits) - 1;
    ((x - x_min) * (max_int as f64) / span).round() as u32
}

pub fn uint_to_float(x_int: u32, x_min: f64, x_max: f64, bits: u32) -> f64 {
    let max_int = (1u32 << bits) - 1;
    ((x_int & max_int) as f64) * (x_max - x_min) / (max_int as f64) + x_min
}

// ---------------------------------------------------------------------------
// 达妙 / 灵足参数寄存器表与故障字典
// ---------------------------------------------------------------------------

pub fn dm_state_desc(code: u8) -> (String, bool) {
    match code {
        0x0 => ("已失能（放松状态）".to_string(), false),
        0x1 => ("已使能（运行中）".to_string(), false),
        0x8 => ("过压保护 — 请检查供电电压是否过高".to_string(), true),
        0x9 => ("欠压保护 — 请检查电池或电源电压是否偏低".to_string(), true),
        0xA => ("过流保护 — 可能堵转或力矩过大，请检查机械卡阻".to_string(), true),
        0xB => ("驱动板 MOS 过温 — 请停机散热".to_string(), true),
        0xC => ("电机线圈过温 — 请停机散热".to_string(), true),
        0xD => ("通信超时丢失 — 检查 CAN 线或降低超时限制".to_string(), true),
        0xE => ("电机过载保护 — 请减小负载或限幅后清错".to_string(), true),
        other => (format!("状态码 0x{:X}", other), other >= 8),
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ParamSpec {
    pub address: u16,
    pub code: String,
    pub label: String,
    /// "float" / "uint32" / "uint8"
    pub value_type: String,
    pub writable: bool,
    pub unit: String,
    pub hint: String,
}

fn spec(
    address: u16,
    code: &str,
    label: &str,
    value_type: &str,
    writable: bool,
    unit: &str,
    hint: &str,
) -> ParamSpec {
    ParamSpec {
        address,
        code: code.to_string(),
        label: label.to_string(),
        value_type: value_type.to_string(),
        writable,
        unit: unit.to_string(),
        hint: hint.to_string(),
    }
}

pub fn dm_param_specs() -> Vec<ParamSpec> {
    vec![
        spec(0x0A, "CTRL_MODE", "控制模式", "uint32", true, "枚举", "1=MIT  2=位置速度  3=速度  4=力位混控(PVT)"),
        spec(0x08, "ESC_ID", "电机接收 ID (CAN ID)", "uint32", true, "HEX", "发送控制指令用的 ID（如 1）"),
        spec(0x07, "MST_ID", "主机反馈 ID", "uint32", true, "HEX", "电机回复反馈帧用的 ID（如 0x11）"),
        spec(0x15, "PMAX", "位置映射量程 PMAX", "float", true, "rad", "须与上位机/下位机代码量程完全一致"),
        spec(0x16, "VMAX", "速度映射量程 VMAX", "float", true, "rad/s", "须与上位机/下位机代码量程完全一致"),
        spec(0x17, "TMAX", "扭矩映射量程 TMAX", "float", true, "N·m", "须与上位机/下位机代码量程完全一致"),
        spec(0x09, "TIMEOUT", "通信超时保护时间", "uint32", true, "50μs", "设为 0 关闭超时报警，常用 50000"),
        spec(0x00, "UV_Value", "欠压保护阈值", "float", true, "V", "低于此电压报错（24V 系统常用 18V）"),
        spec(0x02, "OT_Value", "过温保护阈值", "float", true, "℃", "范围 [80, 200)"),
        spec(0x03, "OC_Value", "过流保护系数", "float", true, "比例", "范围 (0, 1.0)，默认 0.8"),
        spec(0x19, "KP_ASR", "速度环 Kp", "float", true, "", "内部速度环比例增益"),
        spec(0x1A, "KI_ASR", "速度环 Ki", "float", true, "", "内部速度环积分增益"),
        spec(0x1B, "KP_APR", "位置环 Kp", "float", true, "", "内部位置环比例增益"),
        spec(0x1C, "KI_APR", "位置环 Ki", "float", true, "", "内部位置环积分增益"),
        spec(0x23, "can_br", "CAN 波特率编码", "uint32", true, "枚举", "0=125K 3=500K 4=1M（谨慎修改！）"),
        spec(0x3C, "VBus", "当前母线电压", "float", false, "V", "只读：实时供电电压"),
        spec(0x50, "p_m", "电机当前精确位置", "float", false, "rad", "只读：当前轴位置"),
    ]
}

pub fn robstride_param_specs() -> Vec<ParamSpec> {
    vec![
        spec(0x7005, "run_mode", "运行模式", "uint8", true, "枚举", "0=运控MIT  1=PP位置  2=速度  3=电流  5=CSP位置"),
        spec(0x700B, "limit_torque", "转矩限制", "float", true, "N·m", "最大输出力矩安全上限"),
        spec(0x7017, "limit_spd", "CSP 位置限速", "float", true, "rad/s", "位置模式运行最高速度"),
        spec(0x7018, "limit_cur", "速度/位置限流", "float", true, "A", "速度/位置模式电流上限"),
        spec(0x7024, "pp_vel_max", "PP 模式最大速度", "float", true, "rad/s", "插补位置规划速度上限"),
        spec(0x7025, "pp_acc_set", "PP 模式加速度", "float", true, "rad/s²", "插补位置加速度"),
        spec(0x7019, "mech_pos", "当前机械位置", "float", false, "rad", "只读：负载端机械角"),
        spec(0x701B, "mech_vel", "当前机械转速", "float", false, "rad/s", "只读：负载端转速"),
        spec(0x701C, "vbus", "当前母线电压", "float", false, "V", "只读：电源电压"),
    ]
}

pub fn decode_robstride_faults(bits: u8) -> String {
    if bits == 0 {
        return "正常".to_string();
    }
    const FAULTS: [(u8, &str); 6] = [
        (1 << 0, "欠压"),
        (1 << 1, "驱动芯片故障"),
        (1 << 2, "过温"),
        (1 << 3, "磁编码器故障"),
        (1 << 4, "堵转过载"),
        (1 << 5, "未标定"),
    ];
    let names: Vec<&str> = FAULTS
        .iter()
        .filter_map(|&(mask, name)| if (bits & mask) != 0 { Some(name) } else { None })
        .collect();
    if names.is_empty() {
        format!("未知故障(0x{:02X})", bits)
    } else {
        names.join(" / ")
    }
}

// ---------------------------------------------------------------------------
// 达妙 DM 系列协议编码与解码
// ---------------------------------------------------------------------------

pub fn dm_mode_offset(mode: ControlMode) -> u32 {
    match mode {
        ControlMode::Position => 0x100,
        ControlMode::Velocity => 0x200,
        ControlMode::Pvt => 0x300,
        _ => 0x000,
    }
}

pub fn dm_make_special_cmd(cfg: &MotorConfig, cmd_byte: u8, mode: ControlMode) -> CanFrame {
    let can_id = (cfg.tx_id + dm_mode_offset(mode)) & 0x7FF;
    CanFrame::tx(can_id, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, cmd_byte], false)
}

pub fn dm_pack_mit(cfg: &MotorConfig, pos: f64, vel: f64, kp: f64, kd: f64, torque: f64) -> CanFrame {
    let lim = &cfg.limits;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let p_u = float_to_uint(sign * (pos + cfg.zero_offset_rad), -lim.pos_max_rad, lim.pos_max_rad, 16);
    let v_u = float_to_uint(sign * vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12);
    let kp_u = float_to_uint(kp, 0.0, lim.kp_max, 12);
    let kd_u = float_to_uint(kd, 0.0, lim.kd_max, 12);
    let t_u = float_to_uint(sign * torque, -lim.torque_max_nm, lim.torque_max_nm, 12);
    let data = vec![
        ((p_u >> 8) & 0xFF) as u8,
        (p_u & 0xFF) as u8,
        ((v_u >> 4) & 0xFF) as u8,
        ((((v_u & 0x0F) << 4) | ((kp_u >> 8) & 0x0F)) & 0xFF) as u8,
        (kp_u & 0xFF) as u8,
        ((kd_u >> 4) & 0xFF) as u8,
        ((((kd_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F)) & 0xFF) as u8,
        (t_u & 0xFF) as u8,
    ];
    CanFrame::tx(cfg.tx_id & 0x7FF, data, false)
}

pub fn dm_pack_pos_vel(cfg: &MotorConfig, pos: f64, vel_limit: f64) -> CanFrame {
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let p = (sign * (pos + cfg.zero_offset_rad)) as f32;
    let v = vel_limit.abs() as f32;
    let mut data = Vec::with_capacity(8);
    data.extend_from_slice(&p.to_le_bytes());
    data.extend_from_slice(&v.to_le_bytes());
    CanFrame::tx((0x100 + cfg.tx_id) & 0x7FF, data, false)
}

pub fn dm_pack_vel(cfg: &MotorConfig, vel: f64) -> CanFrame {
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let v = (sign * vel) as f32;
    CanFrame::tx((0x200 + cfg.tx_id) & 0x7FF, v.to_le_bytes().to_vec(), false)
}

pub fn dm_pack_pvt(cfg: &MotorConfig, pos: f64, vel_limit: f64, current_ratio: f64) -> CanFrame {
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let p = (sign * (pos + cfg.zero_offset_rad)) as f32;
    let v_u16 = (clamp(vel_limit.abs(), 0.0, 100.0) * 100.0).round() as u16;
    let i_u16 = (clamp(current_ratio, 0.0, 1.0) * 10000.0).round() as u16;
    let mut data = Vec::with_capacity(8);
    data.extend_from_slice(&p.to_le_bytes());
    data.extend_from_slice(&v_u16.to_le_bytes());
    data.extend_from_slice(&i_u16.to_le_bytes());
    CanFrame::tx((0x300 + cfg.tx_id) & 0x7FF, data, false)
}

pub fn dm_make_param_read(tx_id: u32, rid: u16) -> CanFrame {
    let data = vec![
        (tx_id & 0xFF) as u8,
        ((tx_id >> 8) & 0xFF) as u8,
        0x33,
        (rid & 0xFF) as u8,
        0,
        0,
        0,
        0,
    ];
    CanFrame::tx(0x7FF, data, false)
}

pub fn dm_make_param_write(tx_id: u32, rid: u16, value: f64, value_type: &str) -> CanFrame {
    let raw = if value_type == "float" {
        (value as f32).to_le_bytes()
    } else {
        (value.round() as u32).to_le_bytes()
    };
    let mut data = vec![
        (tx_id & 0xFF) as u8,
        ((tx_id >> 8) & 0xFF) as u8,
        0x55,
        (rid & 0xFF) as u8,
    ];
    data.extend_from_slice(&raw);
    CanFrame::tx(0x7FF, data, false)
}

pub fn dm_make_param_save(tx_id: u32) -> CanFrame {
    let data = vec![
        (tx_id & 0xFF) as u8,
        ((tx_id >> 8) & 0xFF) as u8,
        0xAA,
        0x01,
        0,
        0,
        0,
        0,
    ];
    CanFrame::tx(0x7FF, data, false)
}

/// 解析达妙反馈帧或 0x7FF 参数应答帧；返回 (是否更新遥测, 可选参数应答(rid, raw4))。
pub fn dm_parse_feedback(
    cfg: &MotorConfig,
    state: &mut MotorState,
    frame: &CanFrame,
) -> (bool, Option<(u16, [u8; 4])>) {
    if frame.is_ext || frame.can_id != cfg.rx_id || frame.data.len() < 8 {
        return (false, None);
    }
    let d = &frame.data;
    let resp_tx_id = (d[0] as u32) | ((d[1] as u32) << 8);
    if resp_tx_id == cfg.tx_id && matches!(d[2], 0x33 | 0x55 | 0xAA) {
        return (false, Some((d[3] as u16, [d[4], d[5], d[6], d[7]])));
    }

    let err_code = (d[0] >> 4) & 0x0F;
    let p_u = ((d[1] as u32) << 8) | (d[2] as u32);
    let v_u = ((d[3] as u32) << 4) | ((d[4] as u32) >> 4);
    let t_u = (((d[4] & 0x0F) as u32) << 8) | (d[5] as u32);

    let lim = &cfg.limits;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let raw_pos = sign * uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16);
    state.raw_pos_rad = raw_pos;
    state.pos_rad = raw_pos - cfg.zero_offset_rad;
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12);
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12);
    state.mos_temp_c = d[6] as f64;
    state.rotor_temp_c = d[7] as f64;
    state.state_code = err_code;
    let (desc, is_fault) = dm_state_desc(err_code);
    state.enabled = err_code == 0x1;
    state.has_fault = is_fault;
    state.state_text = if err_code == 0x1 {
        "运行中".to_string()
    } else if is_fault {
        "故障".to_string()
    } else {
        "已失能".to_string()
    };
    state.fault_text = desc;
    state.online = true;
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    (true, None)
}

// ---------------------------------------------------------------------------
// 大疆 DJI 系列协议编码与解码
// ---------------------------------------------------------------------------

/// 返回大疆合帧的 (tx_group_id, slot_0_to_3)。
pub fn dji_resolve_group(cfg: &MotorConfig) -> (u32, usize) {
    let idx = cfg.tx_id.saturating_sub(1);
    let slot = (idx % 4) as usize;
    let gid = match cfg.proto_variant.as_str() {
        "gm6020_volt" => if idx < 4 { 0x1FF } else { 0x2FF },
        "gm6020_curr" => if idx < 4 { 0x1FE } else { 0x2FE },
        _ => if idx < 4 { 0x200 } else { 0x1FF },
    };
    (gid, slot)
}

pub fn dji_current_to_raw(cfg: &MotorConfig, current_a: f64) -> i16 {
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let val = match cfg.proto_variant.as_str() {
        "m3508" => clamp(sign * current_a * (16384.0 / 20.0), -16384.0, 16384.0),
        "m2006" => clamp(sign * current_a * (10000.0 / 10.0), -10000.0, 10000.0),
        "gm6020_curr" => clamp(sign * current_a * (16384.0 / 3.0), -16384.0, 16384.0),
        _ => clamp(sign * current_a, -25000.0, 25000.0),
    };
    val.round() as i16
}

pub fn dji_raw_to_current(cfg: &MotorConfig, raw: i16) -> f64 {
    let r = raw as f64;
    match cfg.proto_variant.as_str() {
        "m3508" => r * (20.0 / 16384.0),
        "m2006" => r * (10.0 / 10000.0),
        _ => r * (3.0 / 16384.0),
    }
}

pub fn dji_parse_feedback(cfg: &MotorConfig, state: &mut MotorState, frame: &CanFrame) -> bool {
    if frame.is_ext || frame.can_id != cfg.rx_id || frame.data.len() < 8 {
        return false;
    }
    let d = &frame.data;
    let ecd = u16::from_be_bytes([d[0], d[1]]);
    if ecd >= 8192 {
        return false;
    }
    let rpm = i16::from_be_bytes([d[2], d[3]]);
    let raw_curr = i16::from_be_bytes([d[4], d[5]]);
    let temp_c = d[6];

    if state.rx_count > 0 {
        let delta = (ecd as i32) - (state.raw_ecd as i32);
        if delta > 4096 {
            state.rounds -= 1;
        } else if delta < -4096 {
            state.rounds += 1;
        }
    }
    state.raw_ecd = ecd;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let gear = if cfg.gear_ratio > 0.0 { cfg.gear_ratio } else { 1.0 };
    let rotor_total_rad = (state.rounds as f64) * TAU + ((ecd as f64) / 8192.0) * TAU;
    let raw_pos = sign * rotor_total_rad / gear;
    state.raw_pos_rad = raw_pos;
    state.pos_rad = raw_pos - cfg.zero_offset_rad;
    state.vel_rad_s = sign * (rpm as f64) * RPM_TO_RAD_S / gear;
    state.current_a = sign * dji_raw_to_current(cfg, raw_curr);
    let kt = match cfg.proto_variant.as_str() {
        "m3508" => 0.3,
        "m2006" => 0.18,
        _ => 0.741,
    };
    state.torque_nm = state.current_a * kt;
    state.mos_temp_c = temp_c as f64;
    state.rotor_temp_c = temp_c as f64;
    state.online = true;
    state.has_fault = temp_c >= 75;
    state.fault_text = if state.has_fault {
        format!("电机温度偏高 ({}℃)", temp_c)
    } else {
        "正常".to_string()
    };
    state.state_text = if state.enabled { "运行中" } else { "已失能" }.to_string();
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    true
}

// ---------------------------------------------------------------------------
// 灵足时代 RobStride / 小米 CyberGear 协议
// ---------------------------------------------------------------------------

pub fn rs_make_ext_id(comm_type: u8, data2: u32, target_id: u32) -> u32 {
    (((comm_type & 0x1F) as u32) << 24) | ((data2 & 0xFFFF) << 8) | (target_id & 0xFF)
}

pub fn rs_make_enable(cfg: &MotorConfig) -> CanFrame {
    if cfg.proto_variant == "mit" {
        return CanFrame::tx(cfg.tx_id & 0x7F, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFC], false);
    }
    CanFrame::tx(rs_make_ext_id(0x03, cfg.master_id, cfg.tx_id), vec![0; 8], true)
}

pub fn rs_make_disable(cfg: &MotorConfig, clear_fault: bool) -> CanFrame {
    if cfg.proto_variant == "mit" {
        let tail = if clear_fault { 0xFB } else { 0xFD };
        return CanFrame::tx(cfg.tx_id & 0x7F, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, tail], false);
    }
    CanFrame::tx(
        rs_make_ext_id(0x04, cfg.master_id, cfg.tx_id),
        vec![u8::from(clear_fault), 0, 0, 0, 0, 0, 0, 0],
        true,
    )
}

pub fn rs_make_set_zero(cfg: &MotorConfig) -> CanFrame {
    if cfg.proto_variant == "mit" {
        return CanFrame::tx(cfg.tx_id & 0x7F, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFE], false);
    }
    CanFrame::tx(
        rs_make_ext_id(0x06, cfg.master_id, cfg.tx_id),
        vec![1, 0, 0, 0, 0, 0, 0, 0],
        true,
    )
}

pub fn rs_pack_motion(cfg: &MotorConfig, pos: f64, vel: f64, kp: f64, kd: f64, torque: f64) -> CanFrame {
    let lim = &cfg.limits;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let raw_pos = sign * pos + cfg.zero_offset_rad;
    let raw_vel = sign * vel;
    let raw_tau = sign * torque;
    if cfg.proto_variant == "mit" {
        let p_u = float_to_uint(raw_pos, -lim.pos_max_rad, lim.pos_max_rad, 16);
        let v_u = float_to_uint(raw_vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12);
        let kp_u = float_to_uint(kp, 0.0, lim.kp_max, 12);
        let kd_u = float_to_uint(kd, 0.0, lim.kd_max, 12);
        let t_u = float_to_uint(raw_tau, -lim.torque_max_nm, lim.torque_max_nm, 12);
        let data = vec![
            ((p_u >> 8) & 0xFF) as u8,
            (p_u & 0xFF) as u8,
            ((v_u >> 4) & 0xFF) as u8,
            ((((v_u & 0x0F) << 4) | ((kp_u >> 8) & 0x0F)) & 0xFF) as u8,
            (kp_u & 0xFF) as u8,
            ((kd_u >> 4) & 0xFF) as u8,
            ((((kd_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F)) & 0xFF) as u8,
            (t_u & 0xFF) as u8,
        ];
        return CanFrame::tx(cfg.tx_id & 0x7F, data, false);
    }

    let t_u = float_to_uint(raw_tau, -lim.torque_max_nm, lim.torque_max_nm, 16);
    let p_u = float_to_uint(raw_pos, -lim.pos_max_rad, lim.pos_max_rad, 16) as u16;
    let v_u = float_to_uint(raw_vel, -lim.vel_max_rad_s, lim.vel_max_rad_s, 16) as u16;
    let kp_u = float_to_uint(kp, 0.0, lim.kp_max, 16) as u16;
    let kd_u = float_to_uint(kd, 0.0, lim.kd_max, 16) as u16;
    let mut data = Vec::with_capacity(8);
    data.extend_from_slice(&p_u.to_be_bytes());
    data.extend_from_slice(&v_u.to_be_bytes());
    data.extend_from_slice(&kp_u.to_be_bytes());
    data.extend_from_slice(&kd_u.to_be_bytes());
    CanFrame::tx(rs_make_ext_id(0x01, t_u, cfg.tx_id), data, true)
}

pub fn rs_make_param_read(cfg: &MotorConfig, index: u16) -> CanFrame {
    let idx = index.to_le_bytes();
    let data = vec![idx[0], idx[1], 0, 0, 0, 0, 0, 0];
    CanFrame::tx(rs_make_ext_id(0x11, cfg.master_id, cfg.tx_id), data, true)
}

pub fn rs_make_param_write(cfg: &MotorConfig, index: u16, value: f64, value_type: &str) -> CanFrame {
    let idx = index.to_le_bytes();
    let mut data = vec![idx[0], idx[1], 0, 0];
    if value_type == "uint8" {
        data.extend_from_slice(&[(value.round() as u32 & 0xFF) as u8, 0, 0, 0]);
    } else {
        data.extend_from_slice(&(value as f32).to_le_bytes());
    }
    CanFrame::tx(rs_make_ext_id(0x12, cfg.master_id, cfg.tx_id), data, true)
}

pub fn rs_make_param_save(cfg: &MotorConfig) -> CanFrame {
    CanFrame::tx(
        rs_make_ext_id(0x16, cfg.master_id, cfg.tx_id),
        vec![1, 2, 3, 4, 5, 6, 7, 8],
        true,
    )
}

pub fn rs_parse_feedback(
    cfg: &MotorConfig,
    state: &mut MotorState,
    frame: &CanFrame,
) -> (bool, Option<(u16, [u8; 4])>) {
    let lim = &cfg.limits;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    if cfg.proto_variant == "mit" {
        if frame.is_ext || (frame.can_id & 0xFF) != cfg.master_id || frame.data.len() < 8 {
            return (false, None);
        }
        let d = &frame.data;
        if (d[0] as u32) != cfg.tx_id {
            return (false, None);
        }
        let p_u = ((d[1] as u32) << 8) | (d[2] as u32);
        let v_u = ((d[3] as u32) << 4) | ((d[4] as u32) >> 4);
        let t_u = (((d[4] & 0x0F) as u32) << 8) | (d[5] as u32);
        let tp_u = ((d[6] as u32) << 8) | (d[7] as u32);
        let raw_pos = uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16);
        state.raw_pos_rad = raw_pos;
        state.pos_rad = sign * (raw_pos - cfg.zero_offset_rad);
        state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12);
        state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12);
        state.mos_temp_c = (tp_u as f64) * 0.1;
        state.rotor_temp_c = state.mos_temp_c;
        state.online = true;
        state.rx_count += 1;
        state.last_rx_time = now_secs();
        return (true, None);
    }

    if !frame.is_ext || frame.data.len() < 8 {
        return (false, None);
    }
    let motor_id = (frame.can_id >> 8) & 0xFF;
    if motor_id != cfg.tx_id {
        return (false, None);
    }
    let comm_type = ((frame.can_id >> 24) & 0x1F) as u8;
    let d = &frame.data;
    if comm_type == 0x11 {
        let idx = u16::from_le_bytes([d[0], d[1]]);
        return (false, Some((idx, [d[4], d[5], d[6], d[7]])));
    }
    if comm_type != 0x02 {
        return (false, None);
    }

    let p_u = u16::from_be_bytes([d[0], d[1]]) as u32;
    let v_u = u16::from_be_bytes([d[2], d[3]]) as u32;
    let t_u = u16::from_be_bytes([d[4], d[5]]) as u32;
    let tp_u = u16::from_be_bytes([d[6], d[7]]) as u32;
    let raw_pos = uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16);
    state.raw_pos_rad = raw_pos;
    state.pos_rad = sign * (raw_pos - cfg.zero_offset_rad);
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 16);
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 16);
    state.mos_temp_c = (tp_u as f64) * 0.1;
    state.rotor_temp_c = state.mos_temp_c;
    let fault_bits = ((frame.can_id >> 16) & 0x3F) as u8;
    let pattern = ((frame.can_id >> 22) & 0x03) as u8;
    state.state_code = pattern;
    state.enabled = pattern == 2;
    state.has_fault = fault_bits != 0;
    state.fault_text = decode_robstride_faults(fault_bits);
    state.state_text = match pattern {
        2 => "运行中",
        1 => "标定中",
        _ => "已失能",
    }
    .to_string();
    state.online = true;
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    (true, None)
}

// ---------------------------------------------------------------------------
// 瓴控 LK / 本末 BM / 海泰 HT04 协议
// ---------------------------------------------------------------------------

pub fn lk_make_enable(cfg: &MotorConfig) -> CanFrame {
    CanFrame::tx(0x140 + cfg.tx_id, vec![0x88, 0, 0, 0, 0, 0, 0, 0], false)
}

pub fn lk_make_disable(cfg: &MotorConfig) -> CanFrame {
    CanFrame::tx(0x140 + cfg.tx_id, vec![0x80, 0, 0, 0, 0, 0, 0, 0], false)
}

pub fn lk_make_torque_current(cfg: &MotorConfig, current_a: f64) -> CanFrame {
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let iq_scale = if cfg.limits.torque_max_nm > 0.0 {
        cfg.limits.torque_max_nm
    } else {
        33.0
    };
    let iq_raw = clamp((sign * current_a / iq_scale) * 2048.0, -2000.0, 2000.0).round() as i16;
    let iq_le = iq_raw.to_le_bytes();
    CanFrame::tx(0x140 + cfg.tx_id, vec![0xA1, 0, 0, 0, iq_le[0], iq_le[1], 0, 0], false)
}

pub fn lk_parse_feedback(cfg: &MotorConfig, state: &mut MotorState, frame: &CanFrame) -> bool {
    if frame.is_ext || frame.can_id != (0x140 + cfg.tx_id) || frame.data.len() < 8 {
        return false;
    }
    let d = &frame.data;
    if !matches!(d[0], 0x9C | 0xA1 | 0xA2 | 0xA4) {
        return false;
    }
    let temp_c = d[1] as i8;
    let iq = i16::from_le_bytes([d[2], d[3]]);
    let spd_dps = i16::from_le_bytes([d[4], d[5]]);
    let ecd = u16::from_le_bytes([d[6], d[7]]);
    if state.rx_count > 0 {
        let diff = (ecd as i32) - (state.raw_ecd as i32);
        if diff < -32768 {
            state.rounds += 1;
        } else if diff > 32768 {
            state.rounds -= 1;
        }
    }
    state.raw_ecd = ecd;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let iq_scale = if cfg.limits.torque_max_nm > 0.0 {
        cfg.limits.torque_max_nm
    } else {
        33.0
    };
    let raw_pos = sign * ((state.rounds as f64) * TAU + ((ecd as f64) / 65536.0) * TAU);
    state.raw_pos_rad = raw_pos;
    state.pos_rad = raw_pos - cfg.zero_offset_rad;
    state.vel_rad_s = sign * (spd_dps as f64) * DEG_TO_RAD;
    state.current_a = sign * ((iq as f64) / 2048.0) * iq_scale;
    state.torque_nm = state.current_a * 0.32;
    state.mos_temp_c = temp_c as f64;
    state.rotor_temp_c = temp_c as f64;
    state.online = true;
    state.state_text = if state.enabled { "运行中" } else { "已失能" }.to_string();
    state.fault_text = "正常".to_string();
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    true
}

pub fn bm_parse_feedback(cfg: &MotorConfig, state: &mut MotorState, frame: &CanFrame) -> bool {
    if frame.is_ext || frame.can_id != (0x96 + cfg.tx_id) || frame.data.len() < 8 {
        return false;
    }
    let d = &frame.data;
    let rpm_x10 = i16::from_be_bytes([d[0], d[1]]);
    let cur_raw = i16::from_be_bytes([d[2], d[3]]);
    let ecd = u16::from_be_bytes([d[4], d[5]]);
    let fault = d[6];
    let mode = d[7];

    if state.rx_count > 0 {
        let diff = (ecd as i32) - (state.raw_ecd as i32);
        if diff < -16384 {
            state.rounds += 1;
        } else if diff > 16384 {
            state.rounds -= 1;
        }
    }
    state.raw_ecd = ecd;
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let raw_pos = sign * ((state.rounds as f64) * TAU + ((ecd as f64) / 32768.0) * TAU);
    state.raw_pos_rad = raw_pos;
    state.pos_rad = raw_pos - cfg.zero_offset_rad;
    state.vel_rad_s = sign * ((rpm_x10 as f64) * 0.1) * RPM_TO_RAD_S;
    state.current_a = sign * ((cur_raw as f64) / 32767.0) * 55.0;
    state.torque_nm = state.current_a * 0.25;
    state.state_code = mode;
    state.enabled = mode != 0x09;
    state.has_fault = fault != 0;
    state.fault_text = if fault == 0 {
        "正常".to_string()
    } else {
        format!("故障码 0x{:02X}", fault)
    };
    state.state_text = if state.enabled { "运行中" } else { "已失能" }.to_string();
    state.online = true;
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    true
}

pub fn ht04_parse_feedback(cfg: &MotorConfig, state: &mut MotorState, frame: &CanFrame) -> bool {
    if frame.is_ext || frame.can_id != cfg.rx_id || frame.data.len() < 6 {
        return false;
    }
    let d = &frame.data;
    if d[0] != (cfg.tx_id & 0xFF) as u8 {
        return false;
    }
    let p_u = ((d[1] as u32) << 8) | (d[2] as u32);
    let v_u = ((d[3] as u32) << 4) | ((d[4] as u32) >> 4);
    let t_u = (((d[4] & 0x0F) as u32) << 8) | (d[5] as u32);
    let sign = if cfg.reverse { -1.0 } else { 1.0 };
    let lim = &cfg.limits;
    let raw_pos = sign * uint_to_float(p_u, -lim.pos_max_rad, lim.pos_max_rad, 16);
    state.raw_pos_rad = raw_pos;
    state.pos_rad = raw_pos - cfg.zero_offset_rad;
    state.vel_rad_s = sign * uint_to_float(v_u, -lim.vel_max_rad_s, lim.vel_max_rad_s, 12);
    state.torque_nm = sign * uint_to_float(t_u, -lim.torque_max_nm, lim.torque_max_nm, 12);
    state.online = true;
    state.state_text = if state.enabled { "运行中" } else { "已失能" }.to_string();
    state.fault_text = "正常".to_string();
    state.rx_count += 1;
    state.last_rx_time = now_secs();
    true
}

// ---------------------------------------------------------------------------
// CAN 分析仪中文报文自动注解
// ---------------------------------------------------------------------------

pub fn describe_can_frame(frame: &CanFrame) -> String {
    let cid = frame.can_id;
    let d = &frame.data;
    if frame.is_ext {
        let ctype = ((cid >> 24) & 0x1F) as u8;
        let mid = (cid & 0xFF) as u8;
        let name = match ctype {
            0x00 => "读设备ID".to_string(),
            0x01 => "运控MIT".to_string(),
            0x02 => "状态反馈".to_string(),
            0x03 => "使能".to_string(),
            0x04 => "停止/失能".to_string(),
            0x06 => "设机械零点".to_string(),
            0x07 => "改CAN ID".to_string(),
            0x11 => "读参数".to_string(),
            0x12 => "写参数".to_string(),
            0x16 => "保存参数".to_string(),
            other => format!("Type 0x{:02X}", other),
        };
        return format!("灵足/小米 {} (ID=0x{:02X})", name, mid);
    }

    if cid == 0x7FF && d.len() >= 4 {
        let target = (d[0] as u16) | ((d[1] as u16) << 8);
        let op = match d[2] {
            0x33 => "读寄存器".to_string(),
            0x55 => "写寄存器".to_string(),
            0xAA => "存入Flash".to_string(),
            other => format!("0x{:x}", other),
        };
        return format!("达妙参数 {} ID=0x{:02X} RID=0x{:02X}", op, target, d[3]);
    }

    if d.len() == 8 && d[..7] == [0xFF; 7] {
        let cmd = match d[7] {
            0xFC => "使能".to_string(),
            0xFD => "失能".to_string(),
            0xFE => "保存零点".to_string(),
            0xFB => "清除故障".to_string(),
            other => format!("0x{:x}", other),
        };
        return format!("MIT/达妙 {} (ID=0x{:03X})", cmd, cid);
    }

    if matches!(cid, 0x200 | 0x1FF | 0x2FF | 0x1FE | 0x2FE) {
        return format!("大疆合帧控制 (0x{:03X})", cid);
    }
    if (0x201..=0x20B).contains(&cid) {
        return format!("大疆电机反馈 (#{})", cid - 0x200);
    }
    if (0x141..=0x160).contains(&cid) {
        return format!("瓴控电机 #{}", cid - 0x140);
    }
    if (0x97..=0x9E).contains(&cid) {
        return format!("本末轮毂电机 #{}", cid - 0x96);
    }
    if cid == 0x105 {
        return "本末电机模式设置".to_string();
    }
    if matches!(cid, 0x32 | 0x33) {
        return "本末电机合帧控制".to_string();
    }
    String::new()
}

// ---------------------------------------------------------------------------
// 统一单电机控制帧构建与上位机软闭环
// ---------------------------------------------------------------------------

pub fn build_control_frame_for_motor(
    cfg: &MotorConfig,
    state: &MotorState,
    cmd: &ControlCommand,
    safety_scale: f64,
) -> Vec<CanFrame> {
    let max_vel = cfg.limits.safe_vel_rad_s * safety_scale;
    let max_tau = cfg.limits.safe_torque_nm * safety_scale;

    match cfg.brand {
        MotorBrand::Dm => match cmd.mode {
            ControlMode::Position => {
                let v_lim = clamp(cmd.vel_limit_rad_s, 0.2, max_vel.max(0.2));
                vec![dm_pack_pos_vel(cfg, cmd.target_pos_rad, v_lim)]
            }
            ControlMode::Velocity => {
                let v = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
                vec![dm_pack_vel(cfg, v)]
            }
            ControlMode::Pvt => {
                let v_lim = clamp(cmd.vel_limit_rad_s, 0.2, max_vel.max(0.2));
                vec![dm_pack_pvt(
                    cfg,
                    cmd.target_pos_rad,
                    v_lim,
                    clamp(cmd.current_limit_ratio, 0.05, 1.0),
                )]
            }
            ControlMode::Torque => {
                let tau = clamp(cmd.target_torque_nm, -max_tau, max_tau);
                vec![dm_pack_mit(cfg, 0.0, 0.0, 0.0, 0.0, tau)]
            }
            _ => {
                let tau = clamp(cmd.target_torque_nm, -max_tau, max_tau);
                let vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
                vec![dm_pack_mit(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)]
            }
        },
        MotorBrand::RobStride | MotorBrand::CyberGear => match cmd.mode {
            ControlMode::Position => vec![rs_pack_motion(
                cfg,
                cmd.target_pos_rad,
                0.0,
                cmd.kp.max(15.0),
                cmd.kd.max(1.2),
                0.0,
            )],
            ControlMode::Velocity => {
                let vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
                vec![rs_pack_motion(cfg, 0.0, vel, 0.0, cmd.kd.max(1.5), 0.0)]
            }
            ControlMode::Torque => {
                let tau = clamp(cmd.target_torque_nm, -max_tau, max_tau);
                vec![rs_pack_motion(cfg, 0.0, 0.0, 0.0, 0.0, tau)]
            }
            _ => {
                let tau = clamp(cmd.target_torque_nm, -max_tau, max_tau);
                let vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
                vec![rs_pack_motion(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)]
            }
        },
        MotorBrand::Ht04 => {
            let tau = clamp(cmd.target_torque_nm, -max_tau, max_tau);
            let vel = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
            match cmd.mode {
                ControlMode::Position => {
                    vec![dm_pack_mit(cfg, cmd.target_pos_rad, 0.0, cmd.kp.max(10.0), cmd.kd.max(0.8), 0.0)]
                }
                ControlMode::Velocity => {
                    vec![dm_pack_mit(cfg, 0.0, vel, 0.0, cmd.kd.max(1.0), 0.0)]
                }
                ControlMode::Torque => vec![dm_pack_mit(cfg, 0.0, 0.0, 0.0, 0.0, tau)],
                _ => vec![dm_pack_mit(cfg, cmd.target_pos_rad, vel, cmd.kp, cmd.kd, tau)],
            }
        }
        MotorBrand::Lk => {
            let cur_a = compute_soft_closed_loop_current(state, cmd, max_vel, max_tau);
            vec![lk_make_torque_current(cfg, cur_a)]
        }
        MotorBrand::Dji | MotorBrand::Bm => Vec::new(),
    }
}

/// 为大疆 / 瓴控等纯电流/转矩协议电机提供上位机软速度/位置闭环。
pub fn compute_soft_closed_loop_current(
    state: &MotorState,
    cmd: &ControlCommand,
    max_vel: f64,
    max_cur_a: f64,
) -> f64 {
    match cmd.mode {
        ControlMode::Torque => clamp(cmd.target_torque_nm, -max_cur_a, max_cur_a),
        ControlMode::Velocity => {
            let v_ref = clamp(cmd.target_vel_rad_s, -max_vel, max_vel);
            let err = v_ref - state.vel_rad_s;
            clamp(err * (cmd.kd * 0.6).max(0.3), -max_cur_a, max_cur_a)
        }
        ControlMode::Position => {
            let pos_err = cmd.target_pos_rad - state.pos_rad;
            let v_bound = cmd.vel_limit_rad_s.min(max_vel).max(0.0);
            let v_ref = clamp(pos_err * (cmd.kp * 0.35).max(1.5), -v_bound, v_bound);
            let vel_err = v_ref - state.vel_rad_s;
            clamp(vel_err * (cmd.kd * 0.6).max(0.35), -max_cur_a, max_cur_a)
        }
        _ => {
            let out = cmd.kp * (cmd.target_pos_rad - state.pos_rad) * 0.1
                + cmd.kd * (cmd.target_vel_rad_s - state.vel_rad_s) * 0.5
                + cmd.target_torque_nm;
            clamp(out, -max_cur_a, max_cur_a)
        }
    }
}
