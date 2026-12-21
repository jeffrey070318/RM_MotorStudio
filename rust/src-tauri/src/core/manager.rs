//! 多电机调度管理器：线程安全收发分发、安全限幅、急停全部失能、一键总线扫描与波形历史缓冲。

use crate::core::can_types::{
    now_secs, AdapterKind, CanFrame, ControlCommand, ControlMode, MotorBrand, MotorConfig,
    MotorState, WaveGenConfig,
};
use crate::core::presets::make_config_from_preset;
use crate::core::protocols::{
    bm_parse_feedback, build_control_frame_for_motor, clamp, compute_soft_closed_loop_current,
    describe_can_frame, dji_current_to_raw, dji_parse_feedback, dji_resolve_group,
    dm_make_param_read, dm_make_param_save, dm_make_param_write, dm_make_special_cmd,
    dm_param_specs, dm_parse_feedback, ht04_parse_feedback, lk_make_disable, lk_make_enable,
    lk_parse_feedback, robstride_param_specs, rs_make_disable, rs_make_enable, rs_make_ext_id,
    rs_make_param_read, rs_make_param_save, rs_make_param_write, rs_make_set_zero,
    rs_parse_feedback,
};
use crate::core::transport::{create_transport, CanTransport};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet, VecDeque};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const HISTORY_CAP: usize = 600;
const FRAME_LOG_CAP: usize = 500;

/// 管理器内部持有的单电机完整运行时记录。
#[derive(Debug, Clone)]
pub struct MotorRecord {
    pub config: MotorConfig,
    pub state: MotorState,
    pub command: ControlCommand,
    pub streaming: bool,
    pub wave_gen: WaveGenConfig,
    pub wave_t0: f64,
    pub params: HashMap<u16, f64>,
    pub history_t: VecDeque<f64>,
    pub history_pos: VecDeque<f64>,
    pub history_vel: VecDeque<f64>,
    pub history_torque: VecDeque<f64>,
    pub history_target: VecDeque<f64>,
}

impl MotorRecord {
    pub fn new(config: MotorConfig) -> Self {
        Self {
            config,
            state: MotorState::default(),
            command: ControlCommand::default(),
            streaming: false,
            wave_gen: WaveGenConfig::default(),
            wave_t0: 0.0,
            params: HashMap::new(),
            history_t: VecDeque::with_capacity(HISTORY_CAP),
            history_pos: VecDeque::with_capacity(HISTORY_CAP),
            history_vel: VecDeque::with_capacity(HISTORY_CAP),
            history_torque: VecDeque::with_capacity(HISTORY_CAP),
            history_target: VecDeque::with_capacity(HISTORY_CAP),
        }
    }

    fn current_target_scalar(&self) -> f64 {
        match self.command.mode {
            ControlMode::Position | ControlMode::Mit | ControlMode::Pvt => self.command.target_pos_rad,
            ControlMode::Velocity => self.command.target_vel_rad_s,
            ControlMode::Torque => self.command.target_torque_nm,
            ControlMode::Idle => self.state.pos_rad,
        }
    }

    fn push_history(&mut self, rel_t: f64) {
        if self.history_t.len() >= HISTORY_CAP {
            self.history_t.pop_front();
            self.history_pos.pop_front();
            self.history_vel.pop_front();
            self.history_torque.pop_front();
            self.history_target.pop_front();
        }
        self.history_t.push_back(rel_t);
        self.history_pos.push_back(self.state.pos_rad);
        self.history_vel.push_back(self.state.vel_rad_s);
        self.history_torque.push_back(self.state.torque_nm);
        self.history_target.push_back(self.current_target_scalar());
    }

    fn clear_history(&mut self) {
        self.history_t.clear();
        self.history_pos.clear();
        self.history_vel.clear();
        self.history_torque.clear();
        self.history_target.clear();
    }
}

/// 面向前端的单电机轻量快照（不含 600 点曲线，按需仅返回选中电机曲线）。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MotorSummary {
    pub config: MotorConfig,
    pub state: MotorState,
    pub command: ControlCommand,
    pub streaming: bool,
    pub wave_gen: WaveGenConfig,
    pub params: HashMap<u16, f64>,
}

/// 选中电机的示波器波形序列。
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct ScopeSeries {
    pub t: Vec<f64>,
    pub pos: Vec<f64>,
    pub vel: Vec<f64>,
    pub torque: Vec<f64>,
    pub target: Vec<f64>,
    pub target_mode: ControlMode,
}

/// 前端单次轮询获取的完整遥测快照。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UiSnapshot {
    pub connected: bool,
    pub adapter_kind: AdapterKind,
    pub tx_count: u64,
    pub rx_count: u64,
    pub safety_scale: f64,
    pub tx_rate_hz: f64,
    pub motors: Vec<MotorSummary>,
    pub selected_scope: ScopeSeries,
    pub can_frames: Vec<CanFrame>,
}

struct ManagerState {
    adapter_kind: AdapterKind,
    motors: Vec<MotorRecord>,
    frame_log: VecDeque<CanFrame>,
    tx_count: u64,
    rx_count: u64,
    start_time: f64,
    tx_rate_hz: f64,
    safety_scale: f64,
    scanning: bool,
    scan_frames: Vec<CanFrame>,
}

impl ManagerState {
    fn new() -> Self {
        Self {
            adapter_kind: AdapterKind::DamiaoUsb2Can,
            motors: Vec::new(),
            frame_log: VecDeque::with_capacity(FRAME_LOG_CAP),
            tx_count: 0,
            rx_count: 0,
            start_time: now_secs(),
            tx_rate_hz: 50.0,
            safety_scale: 0.4,
            scanning: false,
            scan_frames: Vec::new(),
        }
    }

    fn find_motor_mut(&mut self, uid: &str) -> Option<&mut MotorRecord> {
        self.motors.iter_mut().find(|r| r.config.uid == uid)
    }

    fn find_motor(&self, uid: &str) -> Option<&MotorRecord> {
        self.motors.iter().find(|r| r.config.uid == uid)
    }

    fn push_log(&mut self, frame: CanFrame) {
        if self.frame_log.len() >= FRAME_LOG_CAP {
            self.frame_log.pop_front();
        }
        self.frame_log.push_back(frame);
    }
}

struct ManagerInner {
    state: Mutex<ManagerState>,
    transport: Mutex<Option<Arc<dyn CanTransport>>>,
    stop_tx: AtomicBool,
    tx_thread: Mutex<Option<JoinHandle<()>>>,
}

impl ManagerInner {
    fn is_connected(&self) -> bool {
        self.transport
            .lock()
            .unwrap()
            .as_ref()
            .map_or(false, |t| t.is_connected())
    }

    fn send_raw(&self, mut frame: CanFrame) -> bool {
        let transport = self.transport.lock().unwrap().clone();
        let Some(transport) = transport else {
            return false;
        };
        if !transport.is_connected() {
            return false;
        }
        frame.direction = "TX".to_string();
        frame.timestamp = now_secs();
        if frame.note.is_empty() {
            frame.note = describe_can_frame(&frame);
        }
        // 在无状态锁条件下发送，避免仿真总线同步回灌触发死锁
        let ok = transport.send(&frame);
        let mut st = self.state.lock().unwrap();
        if ok {
            st.tx_count += 1;
        }
        st.push_log(frame);
        ok
    }

    fn on_rx_frame(&self, mut frame: CanFrame) {
        frame.direction = "RX".to_string();
        frame.timestamp = now_secs();
        frame.note = describe_can_frame(&frame);

        let mut st = self.state.lock().unwrap();
        st.rx_count += 1;
        st.push_log(frame.clone());
        if st.scanning {
            st.scan_frames.push(frame.clone());
        }

        let rel_t = frame.timestamp - st.start_time;
        let dm_specs = dm_param_specs();
        let rs_specs = robstride_param_specs();

        for rec in &mut st.motors {
            let updated = match rec.config.brand {
                MotorBrand::Dm => {
                    let (ok, param) = dm_parse_feedback(&rec.config, &mut rec.state, &frame);
                    if let Some((rid, raw4)) = param {
                        if let Some(spec) = dm_specs.iter().find(|s| s.address == rid) {
                            let val = if spec.value_type == "float" {
                                f32::from_le_bytes(raw4) as f64
                            } else {
                                u32::from_le_bytes(raw4) as f64
                            };
                            rec.params.insert(rid, val);
                            if rid == 0x3C {
                                rec.state.vbus_v = val;
                            }
                        }
                    }
                    ok
                }
                MotorBrand::Dji => dji_parse_feedback(&rec.config, &mut rec.state, &frame),
                MotorBrand::RobStride | MotorBrand::CyberGear => {
                    let (ok, param) = rs_parse_feedback(&rec.config, &mut rec.state, &frame);
                    if let Some((idx, raw4)) = param {
                        if let Some(spec) = rs_specs.iter().find(|s| s.address == idx) {
                            let val = if spec.value_type == "uint8" {
                                raw4[0] as f64
                            } else {
                                f32::from_le_bytes(raw4) as f64
                            };
                            rec.params.insert(idx, val);
                            if idx == 0x701C {
                                rec.state.vbus_v = val;
                            }
                        }
                    }
                    ok
                }
                MotorBrand::Lk => lk_parse_feedback(&rec.config, &mut rec.state, &frame),
                MotorBrand::Bm => bm_parse_feedback(&rec.config, &mut rec.state, &frame),
                MotorBrand::Ht04 => ht04_parse_feedback(&rec.config, &mut rec.state, &frame),
            };
            if updated {
                rec.push_history(rel_t);
            }
        }
    }

    fn flush_dji_groups(&self) {
        let frames: Vec<CanFrame> = {
            let st = self.state.lock().unwrap();
            let mut groups: HashMap<u32, [i16; 4]> = HashMap::new();
            for rec in &st.motors {
                if rec.config.brand != MotorBrand::Dji {
                    continue;
                }
                let (gid, slot) = dji_resolve_group(&rec.config);
                let slots = groups.entry(gid).or_insert([0; 4]);
                if rec.state.enabled && rec.streaming {
                    let max_vel = rec.config.limits.safe_vel_rad_s * st.safety_scale;
                    let max_cur = rec.config.limits.safe_torque_nm * st.safety_scale;
                    let cur = compute_soft_closed_loop_current(&rec.state, &rec.command, max_vel, max_cur);
                    slots[slot] = dji_current_to_raw(&rec.config, cur);
                } else {
                    slots[slot] = 0;
                }
            }
            groups
                .into_iter()
                .map(|(gid, slots)| {
                    let mut payload = Vec::with_capacity(8);
                    for s in slots {
                        payload.extend_from_slice(&s.to_be_bytes());
                    }
                    CanFrame::tx(gid, payload, false)
                })
                .collect()
        };
        for f in frames {
            self.send_raw(f);
        }
    }

    fn flush_bm_groups(&self) {
        let frames: Vec<CanFrame> = {
            let st = self.state.lock().unwrap();
            let mut groups: HashMap<u32, [i16; 4]> = HashMap::new();
            for rec in &st.motors {
                if rec.config.brand != MotorBrand::Bm {
                    continue;
                }
                let gid = if rec.config.tx_id <= 4 { 0x32 } else { 0x33 };
                let slot = (rec.config.tx_id.saturating_sub(1) % 4) as usize;
                let slots = groups.entry(gid).or_insert([0; 4]);
                if rec.state.enabled && rec.streaming {
                    let v = clamp(rec.command.target_vel_rad_s * 100.0, -30000.0, 30000.0) as i16;
                    slots[slot] = if rec.config.reverse { -v } else { v };
                } else {
                    slots[slot] = 0;
                }
            }
            groups
                .into_iter()
                .map(|(gid, slots)| {
                    let mut payload = Vec::with_capacity(8);
                    for s in slots {
                        payload.extend_from_slice(&s.to_be_bytes());
                    }
                    CanFrame::tx(gid, payload, false)
                })
                .collect()
        };
        for f in frames {
            self.send_raw(f);
        }
    }

    fn send_single_motor_ctrl(&self, uid: &str) -> bool {
        let (brand, frames) = {
            let st = self.state.lock().unwrap();
            let Some(rec) = st.find_motor(uid) else {
                return false;
            };
            if matches!(rec.config.brand, MotorBrand::Dji | MotorBrand::Bm) {
                (rec.config.brand, Vec::new())
            } else {
                (
                    rec.config.brand,
                    build_control_frame_for_motor(&rec.config, &rec.state, &rec.command, st.safety_scale),
                )
            }
        };
        if brand == MotorBrand::Dji {
            self.flush_dji_groups();
            return true;
        }
        if brand == MotorBrand::Bm {
            self.flush_bm_groups();
            return true;
        }
        let mut ok = true;
        for f in frames {
            ok = self.send_raw(f) && ok;
        }
        ok
    }
}

/// 面向 Tauri 命令与集成测试的线程安全多电机控制总控中心。
#[derive(Clone)]
pub struct MotorManager {
    inner: Arc<ManagerInner>,
}

impl Default for MotorManager {
    fn default() -> Self {
        Self::new()
    }
}

impl MotorManager {
    pub fn new() -> Self {
        Self {
            inner: Arc::new(ManagerInner {
                state: Mutex::new(ManagerState::new()),
                transport: Mutex::new(None),
                stop_tx: AtomicBool::new(false),
                tx_thread: Mutex::new(None),
            }),
        }
    }

    pub fn connected(&self) -> bool {
        self.inner.is_connected()
    }

    pub fn set_safety_scale(&self, scale: f64) {
        self.inner.state.lock().unwrap().safety_scale = clamp(scale, 0.1, 1.0);
    }

    pub fn set_tx_rate_hz(&self, hz: f64) {
        self.inner.state.lock().unwrap().tx_rate_hz = clamp(hz, 5.0, 200.0);
    }

    pub fn connect(
        &self,
        kind: AdapterKind,
        port: &str,
        can_baudrate: u32,
        serial_baudrate: u32,
    ) -> Result<(), String> {
        self.disconnect();
        let inner_rx = Arc::clone(&self.inner);
        let transport = create_transport(
            kind,
            Arc::new(move |frame| {
                inner_rx.on_rx_frame(frame);
            }),
        );
        transport.open(port, can_baudrate, serial_baudrate)?;

        *self.inner.transport.lock().unwrap() = Some(transport);
        let need_sim_seed = {
            let mut st = self.inner.state.lock().unwrap();
            st.adapter_kind = kind;
            st.start_time = now_secs();
            kind == AdapterKind::Simulator && st.motors.is_empty()
        };

        self.inner.stop_tx.store(false, Ordering::SeqCst);
        let inner_tx = Arc::clone(&self.inner);
        let handle = thread::Builder::new()
            .name("motor-ctrl-loop".to_string())
            .spawn(move || {
                let mut next_tick = Instant::now();
                while !inner_tx.stop_tx.load(Ordering::Relaxed) {
                    let now = now_secs();
                    let (period, stream_uids, has_dji, has_bm) = {
                        let mut st = inner_tx.state.lock().unwrap();
                        let mut uids = Vec::new();
                        let mut dji = false;
                        let mut bm = false;
                        for rec in &mut st.motors {
                            if rec.state.online && (now - rec.state.last_rx_time) > 1.2 {
                                rec.state.online = false;
                                rec.state.state_text = "离线".to_string();
                            }
                            // 实时信号发生器：按当前控制周期在 Rust 线程内零抖动求值
                            if rec.wave_gen.enabled {
                                let val = rec.wave_gen.evaluate((now - rec.wave_t0).max(0.0));
                                rec.command.mode = rec.wave_gen.mode;
                                match rec.wave_gen.mode {
                                    ControlMode::Position => {
                                        rec.command.target_pos_rad = val;
                                        rec.command.kp = rec.command.kp.max(20.0);
                                        rec.command.kd = rec.command.kd.max(1.5);
                                        rec.command.vel_limit_rad_s = rec.command.vel_limit_rad_s.max(5.0);
                                    }
                                    ControlMode::Velocity => {
                                        rec.command.target_vel_rad_s = val;
                                        rec.command.kd = rec.command.kd.max(1.8);
                                    }
                                    ControlMode::Torque => {
                                        rec.command.target_torque_nm = val;
                                    }
                                    _ => {}
                                }
                                rec.streaming = true;
                            }
                            if rec.config.brand == MotorBrand::Dji {
                                dji = true;
                            } else if rec.config.brand == MotorBrand::Bm {
                                bm = true;
                            } else if rec.streaming {
                                uids.push(rec.config.uid.clone());
                            }
                        }
                        let period_us = (1_000_000.0 / st.tx_rate_hz).round().max(5_000.0) as u64;
                        (Duration::from_micros(period_us), uids, dji, bm)
                    };

                    for uid in stream_uids {
                        inner_tx.send_single_motor_ctrl(&uid);
                    }
                    if has_dji {
                        inner_tx.flush_dji_groups();
                    }
                    if has_bm {
                        inner_tx.flush_bm_groups();
                    }

                    next_tick += period;
                    let cur = Instant::now();
                    if next_tick > cur {
                        thread::sleep(next_tick - cur);
                    } else {
                        next_tick = cur;
                    }
                }
            })
            .map_err(|e| format!("启动控制发送线程失败：{}", e))?;
        *self.inner.tx_thread.lock().unwrap() = Some(handle);

        // 仿真演示模式首次连接时自动预置 4 台典型电机并触发一次无害回读
        if need_sim_seed {
            let seeds = [
                make_config_from_preset("dm_4310", "sim_dm4310", Some("DM-J4310 #1"), Some(0x01), Some(0x11), None),
                make_config_from_preset("dm_8009", "sim_dm8009", Some("DM-J8009 #2"), Some(0x02), Some(0x12), None),
                make_config_from_preset("dji_m3508", "sim_m3508", Some("M3508 #1"), Some(1), Some(0x201), None),
                make_config_from_preset("rs_01", "sim_rs01", Some("RS01 #127"), Some(0x7F), Some(0x7F), None),
            ];
            for cfg in seeds.into_iter().flatten() {
                self.add_motor(cfg);
            }
            for uid in ["sim_dm4310", "sim_dm8009", "sim_rs01"] {
                self.disable_motor(uid);
            }
        }
        Ok(())
    }

    pub fn disconnect(&self) {
        self.emergency_stop_all();
        self.inner.stop_tx.store(true, Ordering::SeqCst);
        if let Some(h) = self.inner.tx_thread.lock().unwrap().take() {
            let _ = h.join();
        }
        if let Some(t) = self.inner.transport.lock().unwrap().take() {
            t.close();
        }
    }

    pub fn add_motor(&self, cfg: MotorConfig) -> String {
        let uid = cfg.uid.clone();
        let mut st = self.inner.state.lock().unwrap();
        if let Some(existing) = st.find_motor_mut(&uid) {
            *existing = MotorRecord::new(cfg);
        } else {
            st.motors.push(MotorRecord::new(cfg));
        }
        uid
    }

    pub fn remove_motor(&self, uid: &str) {
        self.inner.state.lock().unwrap().motors.retain(|r| r.config.uid != uid);
    }

    pub fn list_motors(&self) -> Vec<MotorSummary> {
        self.inner
            .state
            .lock()
            .unwrap()
            .motors
            .iter()
            .map(|r| MotorSummary {
                config: r.config.clone(),
                state: r.state.clone(),
                command: r.command.clone(),
                streaming: r.streaming,
                wave_gen: r.wave_gen.clone(),
                params: r.params.clone(),
            })
            .collect()
    }

    pub fn get_motor(&self, uid: &str) -> Option<MotorSummary> {
        self.inner.state.lock().unwrap().find_motor(uid).map(|r| MotorSummary {
            config: r.config.clone(),
            state: r.state.clone(),
            command: r.command.clone(),
            streaming: r.streaming,
            wave_gen: r.wave_gen.clone(),
            params: r.params.clone(),
        })
    }

    pub fn clear_history(&self, uid: Option<&str>) {
        let mut st = self.inner.state.lock().unwrap();
        for rec in &mut st.motors {
            if uid.map_or(true, |u| u == rec.config.uid) {
                rec.clear_history();
            }
        }
    }

    pub fn send_raw(&self, frame: CanFrame) -> bool {
        self.inner.send_raw(frame)
    }

    pub fn clear_frame_log(&self) {
        self.inner.state.lock().unwrap().frame_log.clear();
    }

    pub fn enable_motor(&self, uid: &str) -> bool {
        let action = {
            let mut st = self.inner.state.lock().unwrap();
            let Some(rec) = st.find_motor_mut(uid) else {
                return false;
            };
            let cfg = rec.config.clone();
            let mode = rec.command.mode;
            match cfg.brand {
                MotorBrand::Dm => Some(dm_make_special_cmd(&cfg, 0xFC, mode)),
                MotorBrand::Ht04 => Some(dm_make_special_cmd(&cfg, 0xFC, ControlMode::Mit)),
                MotorBrand::RobStride | MotorBrand::CyberGear => Some(rs_make_enable(&cfg)),
                MotorBrand::Lk => {
                    rec.state.enabled = true;
                    Some(lk_make_enable(&cfg))
                }
                MotorBrand::Dji => {
                    rec.state.enabled = true;
                    rec.state.state_text = "运行中".to_string();
                    return true;
                }
                MotorBrand::Bm => {
                    rec.state.enabled = true;
                    Some(CanFrame::tx(0x105, vec![0x0A; 8], false))
                }
            }
        };
        action.map_or(false, |f| self.send_raw(f))
    }

    pub fn disable_motor(&self, uid: &str) -> bool {
        let (is_dji, frame) = {
            let mut st = self.inner.state.lock().unwrap();
            let Some(rec) = st.find_motor_mut(uid) else {
                return false;
            };
            rec.streaming = false;
            rec.wave_gen.enabled = false;
            rec.command.target_vel_rad_s = 0.0;
            rec.command.target_torque_nm = 0.0;
            let cfg = rec.config.clone();
            let mode = rec.command.mode;
            match cfg.brand {
                MotorBrand::Dm => (false, Some(dm_make_special_cmd(&cfg, 0xFD, mode))),
                MotorBrand::Ht04 => (false, Some(dm_make_special_cmd(&cfg, 0xFD, ControlMode::Mit))),
                MotorBrand::RobStride | MotorBrand::CyberGear => (false, Some(rs_make_disable(&cfg, false))),
                MotorBrand::Lk => {
                    rec.state.enabled = false;
                    (false, Some(lk_make_disable(&cfg)))
                }
                MotorBrand::Dji => {
                    rec.state.enabled = false;
                    rec.state.state_text = "已失能".to_string();
                    (true, None)
                }
                MotorBrand::Bm => {
                    rec.state.enabled = false;
                    (false, Some(CanFrame::tx(0x105, vec![0x09; 8], false)))
                }
            }
        };
        if is_dji {
            self.inner.flush_dji_groups();
            return true;
        }
        frame.map_or(false, |f| self.send_raw(f))
    }

    pub fn clear_error(&self, uid: &str) -> bool {
        let frame = {
            let mut st = self.inner.state.lock().unwrap();
            let Some(rec) = st.find_motor_mut(uid) else {
                return false;
            };
            let cfg = rec.config.clone();
            let mode = rec.command.mode;
            match cfg.brand {
                MotorBrand::Dm => Some(dm_make_special_cmd(&cfg, 0xFB, mode)),
                MotorBrand::RobStride | MotorBrand::CyberGear => Some(rs_make_disable(&cfg, true)),
                _ => {
                    rec.state.has_fault = false;
                    rec.state.fault_text = "正常".to_string();
                    return true;
                }
            }
        };
        frame.map_or(false, |f| self.send_raw(f))
    }

    pub fn zero_motor(&self, uid: &str, hardware_zero: bool) -> (bool, String) {
        let info = {
            let st = self.inner.state.lock().unwrap();
            st.find_motor(uid)
                .map(|r| (r.config.clone(), r.command.mode))
        };
        let Some((cfg, mode)) = info else {
            return (false, "未找到该电机".to_string());
        };

        // 标零前强制失能并停流，防止闭环跳变
        self.disable_motor(uid);
        thread::sleep(Duration::from_millis(30));

        if hardware_zero
            && matches!(
                cfg.brand,
                MotorBrand::Dm | MotorBrand::RobStride | MotorBrand::CyberGear | MotorBrand::Ht04
            )
        {
            let frame = match cfg.brand {
                MotorBrand::Dm => dm_make_special_cmd(&cfg, 0xFE, mode),
                MotorBrand::Ht04 => dm_make_special_cmd(&cfg, 0xFE, ControlMode::Mit),
                _ => rs_make_set_zero(&cfg),
            };
            let ok = self.send_raw(frame);
            if let Some(rec) = self.inner.state.lock().unwrap().find_motor_mut(uid) {
                rec.config.zero_offset_rad = 0.0;
                rec.command.target_pos_rad = 0.0;
            }
            thread::sleep(Duration::from_millis(50));
            self.disable_motor(uid);
            return (
                ok,
                if ok {
                    "已写入电机硬件零点（当前位置已归 0°）".to_string()
                } else {
                    "标零指令发送失败".to_string()
                },
            );
        }

        if let Some(rec) = self.inner.state.lock().unwrap().find_motor_mut(uid) {
            rec.config.zero_offset_rad = rec.state.raw_pos_rad;
            rec.state.pos_rad = 0.0;
            rec.command.target_pos_rad = 0.0;
        }
        (true, "已记录软件零点偏置（当前位置已归 0°）".to_string())
    }

    pub fn set_command(&self, uid: &str, cmd: ControlCommand, streaming: bool, send_once: bool) -> bool {
        {
            let mut st = self.inner.state.lock().unwrap();
            let Some(rec) = st.find_motor_mut(uid) else {
                return false;
            };
            rec.command = cmd;
            rec.streaming = streaming;
        }
        if send_once {
            self.inner.send_single_motor_ctrl(uid)
        } else {
            true
        }
    }

    pub fn stop_streaming(&self, uid: &str) {
        if let Some(rec) = self.inner.state.lock().unwrap().find_motor_mut(uid) {
            rec.streaming = false;
            rec.wave_gen.enabled = false;
        }
    }

    pub fn set_wave_gen(&self, uid: &str, cfg: WaveGenConfig) -> bool {
        let mut st = self.inner.state.lock().unwrap();
        let Some(rec) = st.find_motor_mut(uid) else {
            return false;
        };
        rec.wave_gen = cfg;
        if rec.wave_gen.enabled {
            rec.wave_t0 = now_secs();
            rec.streaming = true;
        }
        true
    }

    pub fn export_configs(&self) -> Vec<MotorConfig> {
        self.inner
            .state
            .lock()
            .unwrap()
            .motors
            .iter()
            .map(|r| r.config.clone())
            .collect()
    }

    pub fn import_configs(&self, configs: Vec<MotorConfig>) -> usize {
        let mut count = 0usize;
        for cfg in configs {
            self.add_motor(cfg);
            count += 1;
        }
        count
    }

    pub fn emergency_stop_all(&self) {
        let uids: Vec<String> = {
            let mut st = self.inner.state.lock().unwrap();
            let mut ids = Vec::with_capacity(st.motors.len());
            for rec in &mut st.motors {
                rec.streaming = false;
                rec.wave_gen.enabled = false;
                rec.command.mode = ControlMode::Idle;
                rec.command.target_vel_rad_s = 0.0;
                rec.command.target_torque_nm = 0.0;
                ids.push(rec.config.uid.clone());
            }
            ids
        };
        for uid in uids {
            self.disable_motor(&uid);
        }
    }

    pub fn enable_all(&self) {
        let uids: Vec<String> = self
            .inner
            .state
            .lock()
            .unwrap()
            .motors
            .iter()
            .map(|r| r.config.uid.clone())
            .collect();
        for uid in uids {
            self.enable_motor(&uid);
        }
    }

    pub fn read_all_params(&self, uid: &str) -> bool {
        let cfg = self
            .inner
            .state
            .lock()
            .unwrap()
            .find_motor(uid)
            .map(|r| r.config.clone());
        let Some(cfg) = cfg else {
            return false;
        };
        if cfg.brand == MotorBrand::Dm {
            for spec in dm_param_specs() {
                self.send_raw(dm_make_param_read(cfg.tx_id, spec.address));
                thread::sleep(Duration::from_millis(8));
            }
            return true;
        }
        if cfg.brand == MotorBrand::RobStride && cfg.proto_variant == "private" {
            for spec in robstride_param_specs() {
                self.send_raw(rs_make_param_read(&cfg, spec.address));
                thread::sleep(Duration::from_millis(8));
            }
            return true;
        }
        false
    }

    pub fn write_param(&self, uid: &str, address: u16, value: f64, value_type: &str) -> bool {
        let cfg = self
            .inner
            .state
            .lock()
            .unwrap()
            .find_motor(uid)
            .map(|r| r.config.clone());
        let Some(cfg) = cfg else {
            return false;
        };
        if cfg.brand == MotorBrand::Dm {
            let ok = self.send_raw(dm_make_param_write(cfg.tx_id, address, value, value_type));
            if ok {
                if let Some(rec) = self.inner.state.lock().unwrap().find_motor_mut(uid) {
                    match address {
                        0x15 => rec.config.limits.pos_max_rad = value,
                        0x16 => rec.config.limits.vel_max_rad_s = value,
                        0x17 => rec.config.limits.torque_max_nm = value,
                        _ => {}
                    }
                }
            }
            return ok;
        }
        if cfg.brand == MotorBrand::RobStride && cfg.proto_variant == "private" {
            return self.send_raw(rs_make_param_write(&cfg, address, value, value_type));
        }
        false
    }

    pub fn save_params_to_flash(&self, uid: &str) -> (bool, String) {
        let cfg = self
            .inner
            .state
            .lock()
            .unwrap()
            .find_motor(uid)
            .map(|r| r.config.clone());
        let Some(cfg) = cfg else {
            return (false, "未找到该电机".to_string());
        };
        self.disable_motor(uid);
        thread::sleep(Duration::from_millis(30));
        if cfg.brand == MotorBrand::Dm {
            let ok = self.send_raw(dm_make_param_save(cfg.tx_id));
            return (
                ok,
                if ok {
                    "已发送达妙参数保存到 Flash 指令（需等待 ~30ms）".to_string()
                } else {
                    "发送失败".to_string()
                },
            );
        }
        if cfg.brand == MotorBrand::RobStride && cfg.proto_variant == "private" {
            let ok = self.send_raw(rs_make_param_save(&cfg));
            return (
                ok,
                if ok {
                    "已发送灵足参数掉电保存指令".to_string()
                } else {
                    "发送失败".to_string()
                },
            );
        }
        (false, "当前电机型号不支持通过 CAN 写入 Flash".to_string())
    }

    /// 安全扫描总线在线电机（仅发无害失能/查询帧，不触发转动）。
    pub fn scan_bus(&self, duration_ms: u64) -> Vec<MotorConfig> {
        if !self.connected() {
            return Vec::new();
        }
        {
            let mut st = self.inner.state.lock().unwrap();
            st.scan_frames.clear();
            st.scanning = true;
        }

        for tx_id in 1..=8u32 {
            self.send_raw(CanFrame::tx(tx_id, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFD], false));
            thread::sleep(Duration::from_millis(5));
        }
        for mid in [0x7Fu32, 1, 2, 3, 4, 5, 6] {
            self.send_raw(CanFrame::tx(rs_make_ext_id(0x00, 0xFD, mid), vec![0; 8], true));
            thread::sleep(Duration::from_millis(5));
        }
        for mid in 1..=4u32 {
            self.send_raw(CanFrame::tx(0x140 + mid, vec![0x9C, 0, 0, 0, 0, 0, 0, 0], false));
            thread::sleep(Duration::from_millis(5));
        }

        thread::sleep(Duration::from_millis(duration_ms.max(150)));
        let (captured, existing_keys): (Vec<CanFrame>, HashSet<(MotorBrand, u32, u32)>) = {
            let mut st = self.inner.state.lock().unwrap();
            st.scanning = false;
            let cap = std::mem::take(&mut st.scan_frames);
            let exist = st
                .motors
                .iter()
                .map(|r| (r.config.brand, r.config.tx_id, r.config.rx_id))
                .collect();
            (cap, exist)
        };

        let mut found: Vec<(String, MotorConfig)> = Vec::new();
        let mut seen_uids: HashSet<String> = HashSet::new();

        for f in captured {
            if f.is_ext {
                let ctype = ((f.can_id >> 24) & 0x1F) as u8;
                let mid = (f.can_id >> 8) & 0xFF;
                if matches!(ctype, 0x00 | 0x02) && mid > 0 {
                    let key = format!("scan_rs_{}", mid);
                    if !existing_keys.contains(&(MotorBrand::RobStride, mid, mid)) && seen_uids.insert(key.clone()) {
                        if let Some(cfg) = make_config_from_preset(
                            "rs_01",
                            &key,
                            Some(&format!("扫描-灵足 RS #{}", mid)),
                            Some(mid),
                            Some(mid),
                            None,
                        ) {
                            found.push((key, cfg));
                        }
                    }
                }
                continue;
            }

            let cid = f.can_id;
            if (0x201..=0x208).contains(&cid) {
                let mid = cid - 0x200;
                let key = format!("scan_dji_{}", mid);
                if !existing_keys.contains(&(MotorBrand::Dji, mid, cid)) && seen_uids.insert(key.clone()) {
                    if let Some(cfg) = make_config_from_preset(
                        "dji_m3508",
                        &key,
                        Some(&format!("扫描-大疆电机 #{}", mid)),
                        Some(mid),
                        Some(cid),
                        None,
                    ) {
                        found.push((key, cfg));
                    }
                }
            } else if (0x209..=0x20B).contains(&cid) {
                let mid = cid - 0x204;
                let key = format!("scan_gm6020_{}", mid);
                if !existing_keys.contains(&(MotorBrand::Dji, mid, cid)) && seen_uids.insert(key.clone()) {
                    if let Some(cfg) = make_config_from_preset(
                        "dji_gm6020_curr",
                        &key,
                        Some(&format!("扫描-GM6020 #{}", mid)),
                        Some(mid),
                        Some(cid),
                        None,
                    ) {
                        found.push((key, cfg));
                    }
                }
            } else if (0x141..=0x160).contains(&cid) {
                let mid = cid - 0x140;
                let key = format!("scan_lk_{}", mid);
                if !existing_keys.contains(&(MotorBrand::Lk, mid, cid)) && seen_uids.insert(key.clone()) {
                    if let Some(cfg) = make_config_from_preset(
                        "lk_mf9025",
                        &key,
                        Some(&format!("扫描-瓴控 #{}", mid)),
                        Some(mid),
                        Some(cid),
                        None,
                    ) {
                        found.push((key, cfg));
                    }
                }
            } else if (0x97..=0x9E).contains(&cid) {
                let mid = cid - 0x96;
                let key = format!("scan_bm_{}", mid);
                if !existing_keys.contains(&(MotorBrand::Bm, mid, cid)) && seen_uids.insert(key.clone()) {
                    if let Some(cfg) = make_config_from_preset(
                        "bm_m1502d",
                        &key,
                        Some(&format!("扫描-本末 #{}", mid)),
                        Some(mid),
                        Some(cid),
                        None,
                    ) {
                        found.push((key, cfg));
                    }
                }
            } else if f.data.len() == 8 && (1..=15).contains(&(f.data[0] & 0x0F)) && cid <= 0x1FF {
                let tx_id = (f.data[0] & 0x0F) as u32;
                let key = format!("scan_dm_{}_{:x}", tx_id, cid);
                if !existing_keys.contains(&(MotorBrand::Dm, tx_id, cid)) && seen_uids.insert(key.clone()) {
                    if let Some(cfg) = make_config_from_preset(
                        "dm_4310",
                        &key,
                        Some(&format!("扫描-达妙 #{}", tx_id)),
                        Some(tx_id),
                        Some(cid),
                        None,
                    ) {
                        found.push((key, cfg));
                    }
                }
            }
        }

        let mut added = Vec::with_capacity(found.len());
        for (_, cfg) in found {
            self.add_motor(cfg.clone());
            added.push(cfg);
        }
        added
    }

    pub fn snapshot(
        &self,
        selected_uid: Option<&str>,
        can_filter: &str,
        include_can_frames: bool,
    ) -> UiSnapshot {
        let connected = self.connected();
        let st = self.inner.state.lock().unwrap();
        let motors: Vec<MotorSummary> = st
            .motors
            .iter()
            .map(|r| MotorSummary {
                config: r.config.clone(),
                state: r.state.clone(),
                command: r.command.clone(),
                streaming: r.streaming,
                wave_gen: r.wave_gen.clone(),
                params: r.params.clone(),
            })
            .collect();

        let selected_scope = selected_uid
            .and_then(|u| st.find_motor(u))
            .map(|r| ScopeSeries {
                t: r.history_t.iter().copied().collect(),
                pos: r.history_pos.iter().copied().collect(),
                vel: r.history_vel.iter().copied().collect(),
                torque: r.history_torque.iter().copied().collect(),
                target: r.history_target.iter().copied().collect(),
                target_mode: r.command.mode,
            })
            .unwrap_or_default();

        let can_frames = if include_can_frames {
            let flt = can_filter.trim().to_lowercase();
            let flt = flt.strip_prefix("0x").unwrap_or(&flt);
            let mut filtered: Vec<CanFrame> = st
                .frame_log
                .iter()
                .rev()
                .take(120)
                .filter(|f| flt.is_empty() || format!("{:x}", f.can_id).contains(flt))
                .take(80)
                .cloned()
                .collect();
            filtered.reverse();
            filtered
        } else {
            Vec::new()
        };

        UiSnapshot {
            connected,
            adapter_kind: st.adapter_kind,
            tx_count: st.tx_count,
            rx_count: st.rx_count,
            safety_scale: st.safety_scale,
            tx_rate_hz: st.tx_rate_hz,
            motors,
            selected_scope,
            can_frames,
        }
    }
}
