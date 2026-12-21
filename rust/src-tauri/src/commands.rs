//! Tauri v2 前后端 IPC 命令集（与 Python MainWindow 功能 1:1 对齐）。

use crate::core::can_types::{
    AdapterKind, CanFrame, ControlCommand, MotorBrand, MotorConfig, WaveGenConfig, CAN_BAUDRATES,
};
use crate::core::manager::{MotorManager, UiSnapshot};
use crate::core::presets::{all_presets, make_config_from_preset, MotorPreset};
use crate::core::protocols::{dm_param_specs, robstride_param_specs, ParamSpec};
use crate::core::transport::{list_serial_ports, SerialPortInfo};
use crate::updater::{self, InstallStatus, UpdateCheckResult};
use serde::{Deserialize, Serialize};
use std::thread;
use std::time::Duration;
use tauri::{AppHandle, State};

pub struct AppState {
    pub manager: MotorManager,
}

impl AppState {
    pub fn new() -> Self {
        Self {
            manager: MotorManager::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct BootstrapData {
    pub presets: Vec<MotorPreset>,
    pub dm_param_specs: Vec<ParamSpec>,
    pub robstride_param_specs: Vec<ParamSpec>,
    pub baudrates: Vec<u32>,
    pub ports: Vec<SerialPortInfo>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ActionResult {
    pub ok: bool,
    pub message: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ParamWriteEntry {
    pub address: u16,
    pub value: f64,
    pub value_type: String,
}

#[tauri::command]
pub fn get_bootstrap() -> BootstrapData {
    BootstrapData {
        presets: all_presets(),
        dm_param_specs: dm_param_specs(),
        robstride_param_specs: robstride_param_specs(),
        baudrates: CAN_BAUDRATES.to_vec(),
        ports: list_serial_ports(),
    }
}

#[tauri::command]
pub fn list_ports() -> Vec<SerialPortInfo> {
    list_serial_ports()
}

#[tauri::command]
pub fn connect_device(
    state: State<'_, AppState>,
    kind: AdapterKind,
    port: String,
    can_baudrate: u32,
    serial_baudrate: u32,
) -> Result<String, String> {
    if matches!(kind, AdapterKind::DamiaoUsb2Can | AdapterKind::Slcan) && port.trim().is_empty() {
        return Err("请先插入 USB-CAN 模块并刷新选择有效串口".to_string());
    }
    state
        .manager
        .connect(kind, port.trim(), can_baudrate, serial_baudrate)?;
    let label = if kind == AdapterKind::Simulator {
        "仿真演示".to_string()
    } else if kind == AdapterKind::GsUsb {
        format!("GS_USB · {}k", can_baudrate / 1000)
    } else {
        format!("{} · {}k", port.trim(), can_baudrate / 1000)
    };
    Ok(label)
}

#[tauri::command]
pub fn disconnect_device(state: State<'_, AppState>) {
    state.manager.disconnect();
}

#[tauri::command]
pub fn get_snapshot(
    state: State<'_, AppState>,
    selected_uid: Option<String>,
    can_filter: String,
    include_can_frames: bool,
) -> UiSnapshot {
    state
        .manager
        .snapshot(selected_uid.as_deref(), &can_filter, include_can_frames)
}

#[tauri::command]
pub fn set_safety_scale(state: State<'_, AppState>, scale: f64) {
    state.manager.set_safety_scale(scale);
}

#[tauri::command]
pub fn set_tx_rate_hz(state: State<'_, AppState>, hz: f64) {
    state.manager.set_tx_rate_hz(hz);
}

#[tauri::command]
pub fn scan_bus(state: State<'_, AppState>) -> Result<Vec<MotorConfig>, String> {
    if !state.manager.connected() {
        return Err("请先连接设备后再扫描总线".to_string());
    }
    Ok(state.manager.scan_bus(450))
}

#[tauri::command]
pub fn add_motor_from_preset(
    state: State<'_, AppState>,
    preset_key: String,
    name: String,
    tx_id: u32,
    rx_id: u32,
    reverse: bool,
    safe_torque_nm: f64,
) -> Result<MotorConfig, String> {
    let idx = state.manager.list_motors().len() + 1;
    let uid = format!("{}_{}_{}", preset_key, tx_id, idx);
    let mut cfg = make_config_from_preset(
        &preset_key,
        &uid,
        Some(&name),
        Some(tx_id),
        Some(rx_id),
        None,
    )
    .ok_or_else(|| format!("未知电机预设：{}", preset_key))?;
    cfg.reverse = reverse;
    cfg.limits.safe_torque_nm = safe_torque_nm.clamp(0.2, 120.0);
    state.manager.add_motor(cfg.clone());
    if state.manager.connected()
        && matches!(
            cfg.brand,
            MotorBrand::Dm | MotorBrand::RobStride | MotorBrand::CyberGear
        )
    {
        state.manager.disable_motor(&cfg.uid);
    }
    Ok(cfg)
}

#[tauri::command]
pub fn remove_motor(state: State<'_, AppState>, uid: String) {
    state.manager.disable_motor(&uid);
    state.manager.remove_motor(&uid);
}

#[tauri::command]
pub fn enable_motor(state: State<'_, AppState>, uid: String) -> bool {
    state.manager.enable_motor(&uid)
}

#[tauri::command]
pub fn disable_motor(state: State<'_, AppState>, uid: String) -> bool {
    state.manager.disable_motor(&uid)
}

#[tauri::command]
pub fn clear_error(state: State<'_, AppState>, uid: String) -> bool {
    state.manager.clear_error(&uid)
}

#[tauri::command]
pub fn zero_motor(
    state: State<'_, AppState>,
    uid: String,
    hardware_zero: bool,
) -> ActionResult {
    let (ok, message) = state.manager.zero_motor(&uid, hardware_zero);
    ActionResult { ok, message }
}

#[tauri::command]
pub fn soft_zero_all(state: State<'_, AppState>) -> usize {
    let motors = state.manager.list_motors();
    let n = motors.len();
    for m in motors {
        state.manager.zero_motor(&m.config.uid, false);
    }
    n
}

#[tauri::command]
pub fn enable_all(state: State<'_, AppState>) {
    state.manager.enable_all();
}

#[tauri::command]
pub fn emergency_stop_all(state: State<'_, AppState>) {
    state.manager.emergency_stop_all();
}

#[tauri::command]
pub fn set_command(
    state: State<'_, AppState>,
    uid: String,
    cmd: ControlCommand,
    streaming: bool,
    send_once: bool,
) -> bool {
    state.manager.set_command(&uid, cmd, streaming, send_once)
}

#[tauri::command]
pub fn stop_streaming(state: State<'_, AppState>, uid: String) {
    state.manager.stop_streaming(&uid);
}

#[tauri::command]
pub fn set_wave_gen(state: State<'_, AppState>, uid: String, cfg: WaveGenConfig) -> bool {
    state.manager.set_wave_gen(&uid, cfg)
}

#[tauri::command]
pub fn export_motors_config(state: State<'_, AppState>) -> Vec<MotorConfig> {
    state.manager.export_configs()
}

#[tauri::command]
pub fn import_motors_config(state: State<'_, AppState>, configs: Vec<MotorConfig>) -> usize {
    state.manager.import_configs(configs)
}

#[tauri::command]
pub fn clear_history(state: State<'_, AppState>, uid: Option<String>) {
    state.manager.clear_history(uid.as_deref());
}

#[tauri::command]
pub fn read_all_params(state: State<'_, AppState>, uid: String) -> bool {
    state.manager.read_all_params(&uid)
}

#[tauri::command]
pub fn write_params_batch(
    state: State<'_, AppState>,
    uid: String,
    entries: Vec<ParamWriteEntry>,
) -> Result<usize, String> {
    if !state.manager.connected() {
        return Err("请先连接设备".to_string());
    }
    let mut written = 0usize;
    for e in entries {
        if state
            .manager
            .write_param(&uid, e.address, e.value, &e.value_type)
        {
            written += 1;
            thread::sleep(Duration::from_millis(10));
        }
    }
    Ok(written)
}

#[tauri::command]
pub fn save_params_to_flash(state: State<'_, AppState>, uid: String) -> ActionResult {
    let (ok, message) = state.manager.save_params_to_flash(&uid);
    ActionResult { ok, message }
}

#[tauri::command]
pub fn clear_frame_log(state: State<'_, AppState>) {
    state.manager.clear_frame_log();
}

#[tauri::command]
pub fn send_raw_can(
    state: State<'_, AppState>,
    can_id: u32,
    data: Vec<u8>,
    is_ext: bool,
) -> Result<bool, String> {
    if !state.manager.connected() {
        return Err("请先连接 USB-CAN 适配器".to_string());
    }
    if data.len() > 8 {
        return Err("经典 CAN 数据帧最多 8 字节".to_string());
    }
    Ok(state.manager.send_raw(CanFrame::tx(can_id, data, is_ext)))
}

#[tauri::command]
pub fn get_install_status() -> Result<InstallStatus, String> {
    updater::get_install_status()
}

#[tauri::command]
pub fn install_locally(create_desktop_shortcut: bool) -> Result<String, String> {
    updater::install_locally(create_desktop_shortcut)
}

#[tauri::command]
pub fn uninstall_locally() -> Result<String, String> {
    updater::uninstall_locally()
}

#[tauri::command]
pub fn check_for_updates() -> Result<UpdateCheckResult, String> {
    updater::check_for_updates()
}

#[tauri::command]
pub fn download_and_apply_update(app: AppHandle, download_url: String) -> Result<String, String> {
    let msg = updater::download_and_apply_update(&download_url)?;
    app.exit(0);
    Ok(msg)
}
