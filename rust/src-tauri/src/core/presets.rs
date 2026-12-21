//! 多品牌 CAN 电机型号预设库（7 大品牌 16 款型号，一键填入量程、减速比与安全限幅）。

use crate::core::can_types::{MotorBrand, MotorConfig, MotorLimits};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MotorPreset {
    pub key: String,
    pub label: String,
    pub brand: MotorBrand,
    pub model: String,
    pub proto_variant: String,
    pub default_tx_id: u32,
    pub default_rx_id: u32,
    pub default_master_id: u32,
    pub gear_ratio: f64,
    pub limits: MotorLimits,
    pub summary: String,
}

fn preset(
    key: &str,
    label: &str,
    brand: MotorBrand,
    model: &str,
    proto_variant: &str,
    default_tx_id: u32,
    default_rx_id: u32,
    default_master_id: u32,
    gear_ratio: f64,
    limits: MotorLimits,
    summary: &str,
) -> MotorPreset {
    MotorPreset {
        key: key.to_string(),
        label: label.to_string(),
        brand,
        model: model.to_string(),
        proto_variant: proto_variant.to_string(),
        default_tx_id,
        default_rx_id,
        default_master_id,
        gear_ratio,
        limits,
        summary: summary.to_string(),
    }
}

fn lim(
    pos_max_rad: f64,
    vel_max_rad_s: f64,
    torque_max_nm: f64,
    kp_max: f64,
    kd_max: f64,
    safe_vel_rad_s: f64,
    safe_torque_nm: f64,
) -> MotorLimits {
    MotorLimits {
        pos_max_rad,
        vel_max_rad_s,
        torque_max_nm,
        kp_max,
        kd_max,
        safe_vel_rad_s,
        safe_torque_nm,
    }
}

pub fn all_presets() -> Vec<MotorPreset> {
    vec![
        // 达妙 DM 全系（核对 cmjang/DM_Control_Python DM_CAN.py & damiao.h 官方 Limit_Param）
        preset(
            "dm_4310",
            "达妙 DM-J4310-2EC (24V)",
            MotorBrand::Dm,
            "DM-J4310",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 30.0, 10.0, 500.0, 5.0, 5.0, 2.5),
            "官方默认 PMAX=12.5 / VMAX=30 / TMAX=10（24V）",
        ),
        preset(
            "dm_4310_48v",
            "达妙 DM-J4310-2EC (48V)",
            MotorBrand::Dm,
            "DM-J4310-48V",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 50.0, 10.0, 500.0, 5.0, 6.0, 2.5),
            "官方默认 PMAX=12.5 / VMAX=50 / TMAX=10（48V）",
        ),
        preset(
            "dm_4340",
            "达妙 DM-J4340-2EC (24V)",
            MotorBrand::Dm,
            "DM-J4340",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 8.0, 28.0, 500.0, 5.0, 3.0, 5.0),
            "官方默认 PMAX=12.5 / VMAX=8 / TMAX=28（24V）",
        ),
        preset(
            "dm_4340_48v",
            "达妙 DM-J4340-2EC (48V)",
            MotorBrand::Dm,
            "DM-J4340-48V",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 10.0, 28.0, 500.0, 5.0, 3.5, 5.0),
            "官方默认 PMAX=12.5 / VMAX=10 / TMAX=28（48V）",
        ),
        preset(
            "dm_6006",
            "达妙 DM-J6006-2EC",
            MotorBrand::Dm,
            "DM-J6006",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 45.0, 20.0, 500.0, 5.0, 5.0, 4.0),
            "官方默认 PMAX=12.5 / VMAX=45 / TMAX=20",
        ),
        preset(
            "dm_8006",
            "达妙 DM-J8006-2EC",
            MotorBrand::Dm,
            "DM-J8006",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 45.0, 40.0, 500.0, 5.0, 4.0, 6.0),
            "官方默认 PMAX=12.5 / VMAX=45 / TMAX=40",
        ),
        preset(
            "dm_8009",
            "达妙 DM-J8009 / J8009P",
            MotorBrand::Dm,
            "DM-J8009",
            "mit",
            0x02,
            0x12,
            0x00,
            1.0,
            lim(12.5, 45.0, 54.0, 500.0, 5.0, 4.0, 6.0),
            "官方默认 PMAX=12.5 / VMAX=45 / TMAX=54",
        ),
        preset(
            "dm_10010l",
            "达妙 DM-J10010L-2EC",
            MotorBrand::Dm,
            "DM-J10010L",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 25.0, 200.0, 500.0, 5.0, 2.5, 12.0),
            "官方默认 PMAX=12.5 / VMAX=25 / TMAX=200（高力矩，默认保守限幅）",
        ),
        preset(
            "dm_10010",
            "达妙 DM-J10010-2EC",
            MotorBrand::Dm,
            "DM-J10010",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 20.0, 200.0, 500.0, 5.0, 2.0, 12.0),
            "官方默认 PMAX=12.5 / VMAX=20 / TMAX=200（高力矩，默认保守限幅）",
        ),
        preset(
            "dm_h3510",
            "达妙 DM-H3510",
            MotorBrand::Dm,
            "DM-H3510",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 280.0, 1.0, 500.0, 5.0, 15.0, 0.5),
            "官方默认 PMAX=12.5 / VMAX=280 / TMAX=1（高速直驱）",
        ),
        preset(
            "dm_h6215",
            "达妙 DM-H6215",
            MotorBrand::Dm,
            "DM-H6215",
            "mit",
            0x04,
            0x14,
            0x00,
            1.0,
            lim(12.5, 45.0, 10.0, 500.0, 5.0, 8.0, 1.5),
            "官方默认 PMAX=12.5 / VMAX=45 / TMAX=10（轮毂直驱）",
        ),
        preset(
            "dm_g6220",
            "达妙 DM-G6220",
            MotorBrand::Dm,
            "DM-G6220",
            "mit",
            0x01,
            0x11,
            0x00,
            1.0,
            lim(12.5, 45.0, 10.0, 500.0, 5.0, 6.0, 2.5),
            "官方默认 PMAX=12.5 / VMAX=45 / TMAX=10（云台/关节直驱）",
        ),
        preset(
            "dm_6248p",
            "达妙 DM-J6248P-2EC",
            MotorBrand::Dm,
            "DM-J6248P",
            "mit",
            0x03,
            0x13,
            0x00,
            1.0,
            lim(12.5, 45.0, 18.0, 500.0, 5.0, 3.0, 8.0),
            "峰值 97 N·m，说明书默认量程 PMAX=12.5 / VMAX=45 / TMAX=18",
        ),
        // 大疆 DJI 系列
        preset(
            "dji_m3508",
            "大疆 M3508 + C620 (19:1)",
            MotorBrand::Dji,
            "M3508",
            "m3508",
            1,
            0x201,
            0x00,
            19.2032,
            lim(100.0, 25.0, 20.0, 100.0, 10.0, 6.0, 3.0),
            "电调 ID 1~8（反馈 0x201~0x208），支持上位机软速度/位置闭环",
        ),
        preset(
            "dji_m2006",
            "大疆 M2006 + C610 (36:1)",
            MotorBrand::Dji,
            "M2006",
            "m2006",
            2,
            0x202,
            0x00,
            36.0,
            lim(100.0, 20.0, 10.0, 100.0, 10.0, 5.0, 2.0),
            "电调 ID 1~8（反馈 0x201~0x208），最大电流 ±10 A",
        ),
        preset(
            "dji_gm6020_curr",
            "大疆 GM6020 (电流模式)",
            MotorBrand::Dji,
            "GM6020",
            "gm6020_curr",
            1,
            0x205,
            0x00,
            1.0,
            lim(100.0, 30.0, 3.0, 100.0, 10.0, 6.0, 1.2),
            "拨码 ID 1~7（反馈 0x205~0x20B），电流指令 0x1FE/0x2FE，±3 A",
        ),
        preset(
            "dji_gm6020_volt",
            "大疆 GM6020 (电压模式)",
            MotorBrand::Dji,
            "GM6020-V",
            "gm6020_volt",
            1,
            0x205,
            0x00,
            1.0,
            lim(100.0, 30.0, 25000.0, 100.0, 10.0, 6.0, 8000.0),
            "旧固件兼容电压模式（0x1FF/0x2FF），原始值 ±25000",
        ),
        // 灵足时代 RobStride 系列
        preset(
            "rs_01",
            "灵足时代 RS01 / RS02 (私有扩展帧)",
            MotorBrand::RobStride,
            "RS01",
            "private",
            0x7F,
            0x7F,
            0xFD,
            1.0,
            lim(12.5, 44.0, 17.0, 500.0, 5.0, 5.0, 3.0),
            "出厂默认 ID 127(0x7F)，29 位扩展帧，峰值 17 N·m",
        ),
        preset(
            "rs_03",
            "灵足时代 RS03 (私有扩展帧)",
            MotorBrand::RobStride,
            "RS03",
            "private",
            0x7F,
            0x7F,
            0xFD,
            1.0,
            lim(12.57, 20.0, 60.0, 5000.0, 100.0, 3.0, 8.0),
            "峰值 60 N·m，Kp 上限 5000",
        ),
        preset(
            "rs_04",
            "灵足时代 RS04 (私有扩展帧)",
            MotorBrand::RobStride,
            "RS04",
            "private",
            0x7F,
            0x7F,
            0xFD,
            1.0,
            lim(12.57, 15.0, 120.0, 5000.0, 100.0, 2.0, 10.0),
            "峰值 120 N·m，默认保守安全限矩",
        ),
        preset(
            "rs_01_mit",
            "灵足时代 RS01 (MIT 标准帧)",
            MotorBrand::RobStride,
            "RS01-MIT",
            "mit",
            0x01,
            0xFD,
            0xFD,
            1.0,
            lim(12.5, 44.0, 17.0, 500.0, 5.0, 5.0, 3.0),
            "已切换至 MIT 11 位标准帧协议的灵足电机",
        ),
        // 小米 CyberGear
        preset(
            "cybergear",
            "小米 CyberGear",
            MotorBrand::CyberGear,
            "CyberGear",
            "private",
            0x7F,
            0x7F,
            0xFD,
            1.0,
            lim(12.5, 30.0, 12.0, 500.0, 5.0, 5.0, 2.5),
            "出厂 ID 127(0x7F)，29 位扩展帧，±12 N·m",
        ),
        // 瓴控 LK
        preset(
            "lk_mf9025",
            "瓴控 LK MF9025 / MG",
            MotorBrand::Lk,
            "MF9025",
            "mf9025",
            1,
            0x141,
            0x00,
            1.0,
            lim(100.0, 30.0, 33.0, 100.0, 10.0, 6.0, 4.0),
            "CAN ID = 0x140 + 电机编号(1~32)，支持转矩与上位机软闭环",
        ),
        // 本末 BM
        preset(
            "bm_m1502d",
            "本末科技 M1502D",
            MotorBrand::Bm,
            "M1502D",
            "m1502d",
            1,
            0x97,
            0x00,
            1.0,
            lim(100.0, 30.0, 55.0, 100.0, 10.0, 8.0, 5.0),
            "ID 1~8（反馈 0x96+ID，控制 0x32/0x33，模式 0x105）",
        ),
        // 海泰 HT04
        preset(
            "ht04",
            "海泰机电 HT04",
            MotorBrand::Ht04,
            "HT04",
            "mit",
            0x01,
            0x00,
            0x00,
            1.0,
            lim(95.5, 45.0, 18.0, 500.0, 5.0, 5.0, 3.0),
            "标准 MIT 协议（0xFC 使能 / 0xFD 失能 / 0xFE 标零）",
        ),
    ]
}

pub fn find_preset(key: &str) -> Option<MotorPreset> {
    all_presets().into_iter().find(|p| p.key == key)
}

/// 按预设键创建电机配置，并自动推算对应品牌的收发 CAN ID。
pub fn make_config_from_preset(
    preset_key: &str,
    uid: &str,
    name: Option<&str>,
    tx_id: Option<u32>,
    rx_id: Option<u32>,
    master_id: Option<u32>,
) -> Option<MotorConfig> {
    let p = find_preset(preset_key)?;
    let resolved_tx = tx_id.unwrap_or(p.default_tx_id);
    let resolved_rx = match rx_id {
        Some(v) => v,
        None => match p.brand {
            MotorBrand::Dji => {
                let base = if p.proto_variant.starts_with("gm6020") { 0x205 } else { 0x201 };
                base + resolved_tx.saturating_sub(1)
            }
            MotorBrand::Lk => 0x140 + resolved_tx,
            MotorBrand::Bm => 0x96 + resolved_tx,
            MotorBrand::Dm => {
                if tx_id.is_none() {
                    p.default_rx_id
                } else {
                    0x10 + (resolved_tx & 0x0F)
                }
            }
            _ => {
                if p.proto_variant == "private" {
                    resolved_tx
                } else {
                    p.default_rx_id
                }
            }
        },
    };

    Some(MotorConfig {
        uid: uid.to_string(),
        name: name
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_string)
            .unwrap_or_else(|| format!("{} #{}", p.model, resolved_tx)),
        brand: p.brand,
        model: p.model,
        tx_id: resolved_tx,
        rx_id: resolved_rx,
        master_id: master_id.unwrap_or(p.default_master_id),
        proto_variant: p.proto_variant,
        gear_ratio: p.gear_ratio,
        reverse: false,
        zero_offset_rad: 0.0,
        limits: p.limits,
    })
}
