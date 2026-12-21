//! USB 转 CAN 传输后端：达妙 USB2CAN、SLCAN/CANable、GS_USB(CandleLight) 与内置物理仿真总线。

use crate::core::can_types::{
    dm_usb2can_baud_index, slcan_baud_cmd, AdapterKind, CanFrame,
};
use serde::{Deserialize, Serialize};
use serialport::{ClearBuffer, SerialPort, SerialPortType};
use std::collections::HashMap;
use std::f64::consts::TAU;
use std::io::{ErrorKind, Read, Write};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::Duration;

pub type FrameCallback = Arc<dyn Fn(CanFrame) + Send + Sync>;

/// 本机串口设备描述。
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SerialPortInfo {
    pub device: String,
    pub description: String,
    pub hwid: String,
    pub likely_can: bool,
}

/// 枚举本机串口并标记疑似 USB 转 CAN / 串口调试器设备。
pub fn list_serial_ports() -> Vec<SerialPortInfo> {
    const KEYWORDS: [&str; 10] = [
        "usb", "ch340", "cp210", "stm", "can", "cdc", "ftdi", "serial", "gd32", "damiao",
    ];
    let mut ports = Vec::new();
    let Ok(raw_ports) = serialport::available_ports() else {
        return ports;
    };
    for p in raw_ports {
        let (description, hwid, is_bt) = match p.port_type {
            SerialPortType::UsbPort(u) => {
                let prod = u.product.unwrap_or_default();
                let mfg = u.manufacturer.unwrap_or_default();
                let desc = if !prod.is_empty() {
                    prod
                } else if !mfg.is_empty() {
                    mfg
                } else {
                    p.port_name.clone()
                };
                let hw = format!("USB VID:PID={:04X}:{:04X}", u.vid, u.pid);
                (desc, hw, false)
            }
            SerialPortType::BluetoothPort => ("Bluetooth Serial".to_string(), "BT".to_string(), true),
            SerialPortType::PciPort => ("PCI Serial".to_string(), "PCI".to_string(), false),
            SerialPortType::Unknown => (p.port_name.clone(), String::new(), false),
        };
        let lower = format!("{} {}", description, hwid).to_lowercase();
        let bt = is_bt || lower.contains("bluetooth") || lower.contains("bthenum") || lower.contains("蓝牙");
        let likely = !bt && KEYWORDS.iter().any(|k| lower.contains(k));
        ports.push(SerialPortInfo {
            device: p.port_name,
            description,
            hwid,
            likely_can: likely,
        });
    }
    ports.sort_by(|a, b| (!a.likely_can).cmp(&(!b.likely_can)).then_with(|| a.device.cmp(&b.device)));
    ports
}

// ---------------------------------------------------------------------------
// 达妙 USB2CAN 开放串口协议编解码（30 字节发 / 16 字节收）
// ---------------------------------------------------------------------------

pub fn encode_dm_usb2can_tx(frame: &CanFrame, ack: bool) -> [u8; 30] {
    let mut out = [0u8; 30];
    let dlc = frame.data.len().min(8);
    let mask = if frame.is_ext { 0x1FFF_FFFF } else { 0x7FF };
    out[0] = 0x55;
    out[1] = 0xAA;
    out[2] = 0x1E;
    out[3] = if ack { 0x01 } else { 0x03 };
    out[4..8].copy_from_slice(&1u32.to_le_bytes()); // 发送次数 = 1
    out[8..12].copy_from_slice(&0u32.to_le_bytes()); // 间隔 = 0
    out[12] = u8::from(frame.is_ext);
    out[13..17].copy_from_slice(&(frame.can_id & mask).to_le_bytes());
    out[17] = u8::from(frame.is_rtr);
    out[18] = dlc as u8;
    out[19] = 0; // idAcc
    out[20] = 0; // dataAcc
    out[21..21 + dlc].copy_from_slice(&frame.data[..dlc]);
    out[29] = 0x00; // CRC 底层未解析
    out
}

pub fn encode_dm_usb2can_baud(baudrate: u32) -> [u8; 5] {
    [0x55, 0x05, dm_usb2can_baud_index(baudrate), 0xAA, 0x55]
}

/// 从流式缓冲中提取全部完整的 16 字节达妙 USB2CAN 接收帧（仅保留 CMD=0x11 有效 CAN 帧）。
pub fn parse_dm_usb2can_stream(buf: &mut Vec<u8>) -> Vec<CanFrame> {
    let mut frames = Vec::new();
    while buf.len() >= 16 {
        let Some(head) = buf.iter().position(|&b| b == 0xAA) else {
            buf.clear();
            break;
        };
        if head > 0 {
            buf.drain(..head);
        }
        if buf.len() < 16 {
            break;
        }
        if buf[15] != 0x55 {
            buf.remove(0);
            continue;
        }
        let raw: Vec<u8> = buf.drain(..16).collect();
        if raw[1] != 0x11 {
            continue;
        }
        let fmt = raw[2];
        let dlc = ((fmt & 0x3F) as usize).min(8);
        let is_ext = ((fmt >> 6) & 0x01) != 0;
        let is_rtr = ((fmt >> 7) & 0x01) != 0;
        let can_id = u32::from_le_bytes([raw[3], raw[4], raw[5], raw[6]]);
        let data = raw[7..7 + dlc].to_vec();
        frames.push(CanFrame::rx(can_id, data, is_ext, is_rtr));
    }
    frames
}

// ---------------------------------------------------------------------------
// SLCAN / CANable (Lawicel ASCII) 编解码
// ---------------------------------------------------------------------------

pub fn encode_slcan_tx(frame: &CanFrame) -> Vec<u8> {
    let dlc = frame.data.len().min(8);
    let mut hex_data = String::with_capacity(dlc * 2);
    if !frame.is_rtr {
        for &b in &frame.data[..dlc] {
            hex_data.push_str(&format!("{:02X}", b));
        }
    }
    if frame.is_ext {
        let prefix = if frame.is_rtr { 'R' } else { 'T' };
        format!("{}{:08X}{}{}\r", prefix, frame.can_id & 0x1FFF_FFFF, dlc, hex_data).into_bytes()
    } else {
        let prefix = if frame.is_rtr { 'r' } else { 't' };
        format!("{}{:03X}{}{}\r", prefix, frame.can_id & 0x7FF, dlc, hex_data).into_bytes()
    }
}

pub fn parse_slcan_line(line: &[u8]) -> Option<CanFrame> {
    if line.len() < 5 {
        return None;
    }
    let text = String::from_utf8_lossy(line);
    let text = text.trim();
    let tag = text.chars().next()?;
    let (is_ext, is_rtr) = match tag {
        't' => (false, false),
        'T' => (true, false),
        'r' => (false, true),
        'R' => (true, true),
        _ => return None,
    };
    let id_len = if is_ext { 8 } else { 3 };
    if text.len() < 1 + id_len + 1 {
        return None;
    }
    let can_id = u32::from_str_radix(&text[1..1 + id_len], 16).ok()?;
    let dlc = usize::from_str_radix(&text[1 + id_len..2 + id_len], 16).ok()?;
    if dlc > 8 {
        return None;
    }
    let data = if is_rtr {
        Vec::new()
    } else {
        let start = 2 + id_len;
        let end = start + dlc * 2;
        if text.len() < end {
            return None;
        }
        let hex_slice = &text[start..end];
        let mut bytes = Vec::with_capacity(dlc);
        for i in 0..dlc {
            bytes.push(u8::from_str_radix(&hex_slice[i * 2..i * 2 + 2], 16).ok()?);
        }
        bytes
    };
    Some(CanFrame::rx(can_id, data, is_ext, is_rtr))
}

// ---------------------------------------------------------------------------
// GS_USB / CandleLight 原生 USB 帧编解码与位定时求解
// ---------------------------------------------------------------------------

const GS_USB_ECHO_RX: u32 = 0xFFFF_FFFF;
const CAN_EFF_FLAG: u32 = 0x8000_0000;
const CAN_RTR_FLAG: u32 = 0x4000_0000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct GsUsbBitTiming {
    pub prop_seg: u32,
    pub phase_seg1: u32,
    pub phase_seg2: u32,
    pub sjw: u32,
    pub brp: u32,
}

impl GsUsbBitTiming {
    pub fn to_le_bytes(self) -> [u8; 20] {
        let mut buf = [0u8; 20];
        buf[0..4].copy_from_slice(&self.prop_seg.to_le_bytes());
        buf[4..8].copy_from_slice(&self.phase_seg1.to_le_bytes());
        buf[8..12].copy_from_slice(&self.phase_seg2.to_le_bytes());
        buf[12..16].copy_from_slice(&self.sjw.to_le_bytes());
        buf[16..20].copy_from_slice(&self.brp.to_le_bytes());
        buf
    }
}

/// 为 GS_USB 设备求解接近 87.5% 采样点的 CAN 位定时参数。
pub fn compute_gs_usb_bittiming(
    fclk_can: u32,
    bitrate: u32,
    tseg1_max: u32,
    tseg2_max: u32,
    brp_min: u32,
    brp_max: u32,
) -> Option<GsUsbBitTiming> {
    if bitrate == 0 || fclk_can == 0 {
        return None;
    }
    let mut best: Option<(u32, GsUsbBitTiming)> = None;
    for tq in (8..=20).rev() {
        let denom = bitrate.saturating_mul(tq);
        if denom == 0 || fclk_can % denom != 0 {
            continue;
        }
        let brp = fclk_can / denom;
        if brp < brp_min.max(1) || brp > brp_max {
            continue;
        }
        // 目标采样点 ~87.5%（(1 + tseg1) / tq）
        let tseg2 = ((tq as f64) * 0.125).round().max(1.0) as u32;
        let tseg1 = tq.saturating_sub(1 + tseg2);
        if tseg1 == 0 || tseg1 > tseg1_max || tseg2 > tseg2_max {
            continue;
        }
        let prop_seg = (tseg1 / 2).max(1);
        let phase_seg1 = tseg1 - prop_seg;
        let sample_permille = ((1 + tseg1) * 1000) / tq;
        let err = sample_permille.abs_diff(875);
        let candidate = GsUsbBitTiming {
            prop_seg,
            phase_seg1,
            phase_seg2: tseg2,
            sjw: tseg2.min(1),
            brp,
        };
        if best.map_or(true, |(best_err, _)| err < best_err) {
            best = Some((err, candidate));
        }
    }
    best.map(|(_, bt)| bt)
}

pub fn encode_gs_usb_frame(frame: &CanFrame) -> [u8; 20] {
    let mut out = [0u8; 20];
    let mut cid = if frame.is_ext {
        (frame.can_id & 0x1FFF_FFFF) | CAN_EFF_FLAG
    } else {
        frame.can_id & 0x7FF
    };
    if frame.is_rtr {
        cid |= CAN_RTR_FLAG;
    }
    let dlc = frame.data.len().min(8);
    out[0..4].copy_from_slice(&0u32.to_le_bytes()); // echo_id = 0 表示主机发送
    out[4..8].copy_from_slice(&cid.to_le_bytes());
    out[8] = dlc as u8;
    out[12..12 + dlc].copy_from_slice(&frame.data[..dlc]);
    out
}

pub fn decode_gs_usb_frame(raw: &[u8]) -> Option<CanFrame> {
    if raw.len() < 20 {
        return None;
    }
    let echo_id = u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]);
    if echo_id != GS_USB_ECHO_RX {
        return None; // 忽略设备发回的 TX 回显帧
    }
    let raw_id = u32::from_le_bytes([raw[4], raw[5], raw[6], raw[7]]);
    let is_ext = (raw_id & CAN_EFF_FLAG) != 0;
    let is_rtr = (raw_id & CAN_RTR_FLAG) != 0;
    let can_id = if is_ext { raw_id & 0x1FFF_FFFF } else { raw_id & 0x7FF };
    let dlc = (raw[8] as usize).min(8);
    Some(CanFrame::rx(can_id, raw[12..12 + dlc].to_vec(), is_ext, is_rtr))
}

// ---------------------------------------------------------------------------
// 统一传输接口与 4 个具体后端
// ---------------------------------------------------------------------------

pub trait CanTransport: Send + Sync {
    fn open(&self, port: &str, can_baudrate: u32, serial_baudrate: u32) -> Result<(), String>;
    fn close(&self);
    fn send(&self, frame: &CanFrame) -> bool;
    fn is_connected(&self) -> bool;
}

/// 达妙 USB2CAN 串口传输后端（默认 921600 bps）。
pub struct DamiaoUsb2CanTransport {
    rx_cb: FrameCallback,
    connected: Arc<AtomicBool>,
    stop: Arc<AtomicBool>,
    tx_port: Mutex<Option<Box<dyn SerialPort>>>,
    rx_thread: Mutex<Option<JoinHandle<()>>>,
}

impl DamiaoUsb2CanTransport {
    pub fn new(rx_cb: FrameCallback) -> Self {
        Self {
            rx_cb,
            connected: Arc::new(AtomicBool::new(false)),
            stop: Arc::new(AtomicBool::new(false)),
            tx_port: Mutex::new(None),
            rx_thread: Mutex::new(None),
        }
    }
}

impl CanTransport for DamiaoUsb2CanTransport {
    fn open(&self, port: &str, can_baudrate: u32, serial_baudrate: u32) -> Result<(), String> {
        self.close();
        let mut ser = serialport::new(port, serial_baudrate)
            .timeout(Duration::from_millis(20))
            .open()
            .map_err(|e| format!("无法打开串口 {}：{}", port, e))?;
        let _ = ser.clear(ClearBuffer::All);
        ser.write_all(&encode_dm_usb2can_baud(can_baudrate))
            .map_err(|e| format!("写入波特率失败：{}", e))?;
        thread::sleep(Duration::from_millis(20));
        let _ = ser.write_all(&[0x55, 0x04, 0xAA, 0x55]);

        let mut rx_port = ser
            .try_clone()
            .map_err(|e| format!("克隆串口接收句柄失败：{}", e))?;
        *self.tx_port.lock().unwrap() = Some(ser);
        self.stop.store(false, Ordering::SeqCst);
        self.connected.store(true, Ordering::SeqCst);

        let stop = Arc::clone(&self.stop);
        let connected = Arc::clone(&self.connected);
        let rx_cb = Arc::clone(&self.rx_cb);
        let handle = thread::Builder::new()
            .name("dm-usb2can-rx".to_string())
            .spawn(move || {
                let mut stream_buf = Vec::with_capacity(256);
                let mut tmp = [0u8; 64];
                while !stop.load(Ordering::Relaxed) {
                    match rx_port.read(&mut tmp) {
                        Ok(n) if n > 0 => {
                            stream_buf.extend_from_slice(&tmp[..n]);
                            for f in parse_dm_usb2can_stream(&mut stream_buf) {
                                rx_cb(f);
                            }
                        }
                        Ok(_) => {}
                        Err(ref e) if e.kind() == ErrorKind::TimedOut => {}
                        Err(_) => {
                            connected.store(false, Ordering::SeqCst);
                            break;
                        }
                    }
                }
            })
            .map_err(|e| format!("启动接收线程失败：{}", e))?;
        *self.rx_thread.lock().unwrap() = Some(handle);
        Ok(())
    }

    fn close(&self) {
        self.connected.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(h) = self.rx_thread.lock().unwrap().take() {
            let _ = h.join();
        }
        *self.tx_port.lock().unwrap() = None;
    }

    fn send(&self, frame: &CanFrame) -> bool {
        if !self.connected.load(Ordering::Relaxed) {
            return false;
        }
        let raw = encode_dm_usb2can_tx(frame, false);
        let mut guard = self.tx_port.lock().unwrap();
        let Some(port) = guard.as_mut() else {
            return false;
        };
        port.write_all(&raw).is_ok()
    }

    fn is_connected(&self) -> bool {
        self.connected.load(Ordering::Relaxed)
    }
}

/// 通用 SLCAN / CANable 串口后端。
pub struct SlcanTransport {
    rx_cb: FrameCallback,
    connected: Arc<AtomicBool>,
    stop: Arc<AtomicBool>,
    tx_port: Mutex<Option<Box<dyn SerialPort>>>,
    rx_thread: Mutex<Option<JoinHandle<()>>>,
}

impl SlcanTransport {
    pub fn new(rx_cb: FrameCallback) -> Self {
        Self {
            rx_cb,
            connected: Arc::new(AtomicBool::new(false)),
            stop: Arc::new(AtomicBool::new(false)),
            tx_port: Mutex::new(None),
            rx_thread: Mutex::new(None),
        }
    }
}

impl CanTransport for SlcanTransport {
    fn open(&self, port: &str, can_baudrate: u32, serial_baudrate: u32) -> Result<(), String> {
        self.close();
        let mut ser = serialport::new(port, serial_baudrate)
            .timeout(Duration::from_millis(20))
            .open()
            .map_err(|e| format!("无法打开 SLCAN 串口 {}：{}", port, e))?;
        let _ = ser.clear(ClearBuffer::All);
        let _ = ser.write_all(b"C\r");
        thread::sleep(Duration::from_millis(20));
        ser.write_all(slcan_baud_cmd(can_baudrate))
            .map_err(|e| format!("设置 SLCAN 波特率失败：{}", e))?;
        thread::sleep(Duration::from_millis(20));
        ser.write_all(b"O\r")
            .map_err(|e| format!("开启 SLCAN 通道失败：{}", e))?;

        let mut rx_port = ser
            .try_clone()
            .map_err(|e| format!("克隆 SLCAN 接收句柄失败：{}", e))?;
        *self.tx_port.lock().unwrap() = Some(ser);
        self.stop.store(false, Ordering::SeqCst);
        self.connected.store(true, Ordering::SeqCst);

        let stop = Arc::clone(&self.stop);
        let connected = Arc::clone(&self.connected);
        let rx_cb = Arc::clone(&self.rx_cb);
        let handle = thread::Builder::new()
            .name("slcan-rx".to_string())
            .spawn(move || {
                let mut buf = Vec::with_capacity(256);
                let mut tmp = [0u8; 64];
                while !stop.load(Ordering::Relaxed) {
                    match rx_port.read(&mut tmp) {
                        Ok(n) if n > 0 => {
                            buf.extend_from_slice(&tmp[..n]);
                            while let Some(pos) = buf.iter().position(|&b| b == b'\r') {
                                let line: Vec<u8> = buf.drain(..pos).collect();
                                buf.remove(0);
                                if let Some(frame) = parse_slcan_line(&line) {
                                    rx_cb(frame);
                                }
                            }
                        }
                        Ok(_) => {}
                        Err(ref e) if e.kind() == ErrorKind::TimedOut => {}
                        Err(_) => {
                            connected.store(false, Ordering::SeqCst);
                            break;
                        }
                    }
                }
            })
            .map_err(|e| format!("启动 SLCAN 接收线程失败：{}", e))?;
        *self.rx_thread.lock().unwrap() = Some(handle);
        Ok(())
    }

    fn close(&self) {
        self.connected.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(h) = self.rx_thread.lock().unwrap().take() {
            let _ = h.join();
        }
        if let Some(mut port) = self.tx_port.lock().unwrap().take() {
            let _ = port.write_all(b"C\r");
        }
    }

    fn send(&self, frame: &CanFrame) -> bool {
        if !self.connected.load(Ordering::Relaxed) {
            return false;
        }
        let raw = encode_slcan_tx(frame);
        let mut guard = self.tx_port.lock().unwrap();
        let Some(port) = guard.as_mut() else {
            return false;
        };
        port.write_all(&raw).is_ok()
    }

    fn is_connected(&self) -> bool {
        self.connected.load(Ordering::Relaxed)
    }
}

/// 原生 GS_USB / CandleLight 免串口 USB 后端（基于 rusb）。
pub struct GsUsbTransport {
    rx_cb: FrameCallback,
    connected: Arc<AtomicBool>,
    stop: Arc<AtomicBool>,
    handle: Mutex<Option<Arc<rusb::DeviceHandle<rusb::GlobalContext>>>>,
    rx_thread: Mutex<Option<JoinHandle<()>>>,
}

impl GsUsbTransport {
    pub fn new(rx_cb: FrameCallback) -> Self {
        Self {
            rx_cb,
            connected: Arc::new(AtomicBool::new(false)),
            stop: Arc::new(AtomicBool::new(false)),
            handle: Mutex::new(None),
            rx_thread: Mutex::new(None),
        }
    }
}

impl CanTransport for GsUsbTransport {
    fn open(&self, port: &str, can_baudrate: u32, _serial_baudrate: u32) -> Result<(), String> {
        const GS_USB_IDS: [(u16, u16); 4] = [
            (0x1D50, 0x606F), // CandleLight / gs_usb
            (0x1209, 0x2323), // InterBiometrics CANable
            (0x1CD2, 0x606F), // CES CANext
            (0x16D0, 0x10B8), // Geschwister Schneider
        ];
        self.close();
        let target_idx: usize = port.trim().parse().unwrap_or(0);
        let devices = rusb::devices().map_err(|e| format!("枚举 USB 设备失败：{}", e))?;
        let mut matched = Vec::new();
        for dev in devices.iter() {
            if let Ok(desc) = dev.device_descriptor() {
                if GS_USB_IDS.contains(&(desc.vendor_id(), desc.product_id())) {
                    matched.push(dev);
                }
            }
        }
        let dev = matched
            .into_iter()
            .nth(target_idx)
            .ok_or_else(|| "未检测到 GS_USB / CandleLight 设备（请确认 WinUSB 驱动已安装）".to_string())?;
        let dev_handle = dev.open().map_err(|e| format!("打开 GS_USB 失败：{}", e))?;
        dev_handle
            .claim_interface(0)
            .map_err(|e| format!("占用 GS_USB 接口 0 失败：{}", e))?;

        let req_out = rusb::request_type(
            rusb::Direction::Out,
            rusb::RequestType::Vendor,
            rusb::Recipient::Interface,
        );
        let req_in = rusb::request_type(
            rusb::Direction::In,
            rusb::RequestType::Vendor,
            rusb::Recipient::Interface,
        );
        let timeout = Duration::from_millis(200);

        // 告知主机字节序（小端 0x0000BEEF）
        dev_handle
            .write_control(req_out, 0, 1, 0, &0x0000_BEEFu32.to_le_bytes(), timeout)
            .map_err(|e| format!("GS_USB 主机格式握手失败：{}", e))?;

        // 读取位定时时钟约束（GS_USB_BREQ_BT_CONST = 4）
        let mut bt_const = [0u8; 40];
        let bt = match dev_handle.read_control(req_in, 4, 0, 0, &mut bt_const, timeout) {
            Ok(n) if n >= 40 => {
                let fclk = u32::from_le_bytes([bt_const[4], bt_const[5], bt_const[6], bt_const[7]]);
                let tseg1_max = u32::from_le_bytes([bt_const[12], bt_const[13], bt_const[14], bt_const[15]]);
                let tseg2_max = u32::from_le_bytes([bt_const[20], bt_const[21], bt_const[22], bt_const[23]]);
                let brp_min = u32::from_le_bytes([bt_const[28], bt_const[29], bt_const[30], bt_const[31]]);
                let brp_max = u32::from_le_bytes([bt_const[32], bt_const[33], bt_const[34], bt_const[35]]);
                compute_gs_usb_bittiming(fclk, can_baudrate, tseg1_max, tseg2_max, brp_min, brp_max)
            }
            _ => compute_gs_usb_bittiming(48_000_000, can_baudrate, 16, 8, 1, 1024),
        }
        .ok_or_else(|| format!("无法为波特率 {} 计算 GS_USB 位定时", can_baudrate))?;

        dev_handle
            .write_control(req_out, 1, 0, 0, &bt.to_le_bytes(), timeout)
            .map_err(|e| format!("设置 GS_USB 波特率失败：{}", e))?;

        // 启动通道 0（GS_USB_BREQ_MODE = 2，mode = 1, flags = 0）
        let mut mode_buf = [0u8; 8];
        mode_buf[0..4].copy_from_slice(&1u32.to_le_bytes());
        dev_handle
            .write_control(req_out, 2, 0, 0, &mode_buf, timeout)
            .map_err(|e| format!("启动 GS_USB 通道失败：{}", e))?;

        let shared = Arc::new(dev_handle);
        *self.handle.lock().unwrap() = Some(Arc::clone(&shared));
        self.stop.store(false, Ordering::SeqCst);
        self.connected.store(true, Ordering::SeqCst);

        let stop = Arc::clone(&self.stop);
        let connected = Arc::clone(&self.connected);
        let rx_cb = Arc::clone(&self.rx_cb);
        let rx_handle = thread::Builder::new()
            .name("gs-usb-rx".to_string())
            .spawn(move || {
                let mut buf = [0u8; 64];
                while !stop.load(Ordering::Relaxed) {
                    match shared.read_bulk(0x81, &mut buf, Duration::from_millis(50)) {
                        Ok(n) if n >= 20 => {
                            if let Some(frame) = decode_gs_usb_frame(&buf[..n]) {
                                rx_cb(frame);
                            }
                        }
                        Ok(_) | Err(rusb::Error::Timeout) => {}
                        Err(_) => {
                            connected.store(false, Ordering::SeqCst);
                            break;
                        }
                    }
                }
            })
            .map_err(|e| format!("启动 GS_USB 接收线程失败：{}", e))?;
        *self.rx_thread.lock().unwrap() = Some(rx_handle);
        Ok(())
    }

    fn close(&self) {
        self.connected.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(h) = self.rx_thread.lock().unwrap().take() {
            let _ = h.join();
        }
        if let Some(dev) = self.handle.lock().unwrap().take() {
            let req_out = rusb::request_type(
                rusb::Direction::Out,
                rusb::RequestType::Vendor,
                rusb::Recipient::Interface,
            );
            let _ = dev.write_control(req_out, 2, 0, 0, &[0u8; 8], Duration::from_millis(100));
            let _ = dev.release_interface(0);
        }
    }

    fn send(&self, frame: &CanFrame) -> bool {
        if !self.connected.load(Ordering::Relaxed) {
            return false;
        }
        let dev = self.handle.lock().unwrap().clone();
        let Some(dev) = dev else {
            return false;
        };
        let raw = encode_gs_usb_frame(frame);
        dev.write_bulk(0x02, &raw, Duration::from_millis(50)).is_ok()
    }

    fn is_connected(&self) -> bool {
        self.connected.load(Ordering::Relaxed)
    }
}

// ---------------------------------------------------------------------------
// 内置免硬件物理仿真总线（DM4310 / DM8009 / M3508 / RS01 50Hz 积分仿真）
// ---------------------------------------------------------------------------

#[derive(Clone)]
enum SimReg {
    Float(f32),
    U32(u32),
}

struct SimDmNode {
    tx_id: u32,
    rx_id: u32,
    p_max: f64,
    v_max: f64,
    t_max: f64,
    pos: f64,
    vel: f64,
    torque: f64,
    enabled: bool,
    ctrl_mode: u32,
    target_pos: f64,
    target_vel: f64,
    target_kp: f64,
    target_kd: f64,
    target_tau: f64,
    mos_temp: f64,
    rotor_temp: f64,
    regs: HashMap<u8, SimReg>,
}

impl SimDmNode {
    fn new(tx_id: u32, rx_id: u32, p_max: f64, v_max: f64, t_max: f64, pos: f64) -> Self {
        let mut regs = HashMap::new();
        regs.insert(0x00, SimReg::Float(18.0));
        regs.insert(0x02, SimReg::Float(100.0));
        regs.insert(0x03, SimReg::Float(0.8));
        regs.insert(0x07, SimReg::U32(rx_id));
        regs.insert(0x08, SimReg::U32(tx_id));
        regs.insert(0x09, SimReg::U32(50000));
        regs.insert(0x0A, SimReg::U32(1));
        regs.insert(0x15, SimReg::Float(p_max as f32));
        regs.insert(0x16, SimReg::Float(v_max as f32));
        regs.insert(0x17, SimReg::Float(t_max as f32));
        regs.insert(0x19, SimReg::Float(0.05));
        regs.insert(0x1A, SimReg::Float(0.005));
        regs.insert(0x1B, SimReg::Float(30.0));
        regs.insert(0x1C, SimReg::Float(0.0));
        regs.insert(0x23, SimReg::U32(4));
        regs.insert(0x3C, SimReg::Float(24.2));
        Self {
            tx_id,
            rx_id,
            p_max,
            v_max,
            t_max,
            pos,
            vel: 0.0,
            torque: 0.0,
            enabled: false,
            ctrl_mode: 1,
            target_pos: 0.0,
            target_vel: 0.0,
            target_kp: 0.0,
            target_kd: 0.0,
            target_tau: 0.0,
            mos_temp: 31.0,
            rotor_temp: 33.0,
            regs,
        }
    }

    fn pack_feedback(&self) -> CanFrame {
        let state_nibble: u8 = if self.enabled { 1 } else { 0 };
        let b0 = ((state_nibble & 0x0F) << 4) | ((self.tx_id as u8) & 0x0F);
        let p_u = sim_f2u(self.pos, -self.p_max, self.p_max, 16);
        let v_u = sim_f2u(self.vel, -self.v_max, self.v_max, 12);
        let t_u = sim_f2u(self.torque, -self.t_max, self.t_max, 12);
        let data = vec![
            b0,
            ((p_u >> 8) & 0xFF) as u8,
            (p_u & 0xFF) as u8,
            ((v_u >> 4) & 0xFF) as u8,
            ((((v_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F)) & 0xFF) as u8,
            (t_u & 0xFF) as u8,
            (self.mos_temp as i32).clamp(0, 255) as u8,
            (self.rotor_temp as i32).clamp(0, 255) as u8,
        ];
        CanFrame::rx(self.rx_id, data, false, false)
    }
}

struct SimDjiNode {
    rx_id: u32,
    pos_rad: f64,
    vel_rad_s: f64,
    cmd_raw: i16,
    temp_c: u8,
}

struct SimRsNode {
    motor_id: u32,
    master_id: u32,
    p_max: f64,
    v_max: f64,
    t_max: f64,
    pos: f64,
    vel: f64,
    torque: f64,
    enabled: bool,
    run_mode: u8,
    target_pos: f64,
    target_vel: f64,
    target_kp: f64,
    target_kd: f64,
    target_tau: f64,
    temp_c: f64,
    vbus: f64,
}

impl SimRsNode {
    fn pack_feedback(&self) -> CanFrame {
        let pattern: u32 = if self.enabled { 2 } else { 0 };
        let ext_id = (0x02 << 24) | (pattern << 22) | (self.motor_id << 8) | self.master_id;
        let p_u = sim_f2u(self.pos, -self.p_max, self.p_max, 16) as u16;
        let v_u = sim_f2u(self.vel, -self.v_max, self.v_max, 16) as u16;
        let t_u = sim_f2u(self.torque, -self.t_max, self.t_max, 16) as u16;
        let tp_u = (self.temp_c * 10.0).round() as u16;
        let mut data = Vec::with_capacity(8);
        data.extend_from_slice(&p_u.to_be_bytes());
        data.extend_from_slice(&v_u.to_be_bytes());
        data.extend_from_slice(&t_u.to_be_bytes());
        data.extend_from_slice(&tp_u.to_be_bytes());
        CanFrame::rx(ext_id, data, true, false)
    }
}

fn sim_f2u(val: f64, vmin: f64, vmax: f64, bits: u32) -> u32 {
    let clamped = val.clamp(vmin, vmax);
    let max_i = ((1u32 << bits) - 1) as f64;
    ((clamped - vmin) * max_i / (vmax - vmin)).round() as u32
}

fn sim_u2f(raw: u32, vmin: f64, vmax: f64, bits: u32) -> f64 {
    let mask = (1u32 << bits) - 1;
    vmin + ((raw & mask) as f64) * (vmax - vmin) / (mask as f64)
}

struct SimNodes {
    dm: HashMap<u32, SimDmNode>,
    dji: HashMap<u32, SimDjiNode>,
    rs: HashMap<u32, SimRsNode>,
}

impl SimNodes {
    fn new() -> Self {
        let mut dm = HashMap::new();
        dm.insert(0x01, SimDmNode::new(0x01, 0x11, 12.5, 30.0, 10.0, 0.35));
        dm.insert(0x02, SimDmNode::new(0x02, 0x12, 6.283, 45.0, 54.0, -0.52));
        let mut dji = HashMap::new();
        dji.insert(
            1,
            SimDjiNode {
                rx_id: 0x201,
                pos_rad: 0.6,
                vel_rad_s: 0.0,
                cmd_raw: 0,
                temp_c: 29,
            },
        );
        let mut rs = HashMap::new();
        rs.insert(
            0x7F,
            SimRsNode {
                motor_id: 0x7F,
                master_id: 0xFD,
                p_max: 12.5,
                v_max: 44.0,
                t_max: 17.0,
                pos: -0.25,
                vel: 0.0,
                torque: 0.0,
                enabled: false,
                run_mode: 0,
                target_pos: 0.0,
                target_vel: 0.0,
                target_kp: 0.0,
                target_kd: 0.0,
                target_tau: 0.0,
                temp_c: 30.5,
                vbus: 24.1,
            },
        );
        Self { dm, dji, rs }
    }
}

pub struct SimCanTransport {
    rx_cb: FrameCallback,
    connected: Arc<AtomicBool>,
    stop: Arc<AtomicBool>,
    nodes: Arc<Mutex<SimNodes>>,
    sim_thread: Mutex<Option<JoinHandle<()>>>,
}

impl SimCanTransport {
    pub fn new(rx_cb: FrameCallback) -> Self {
        Self {
            rx_cb,
            connected: Arc::new(AtomicBool::new(false)),
            stop: Arc::new(AtomicBool::new(false)),
            nodes: Arc::new(Mutex::new(SimNodes::new())),
            sim_thread: Mutex::new(None),
        }
    }

    fn handle_dm_param(nodes: &mut SimNodes, frame: &CanFrame) -> Vec<CanFrame> {
        let d = &frame.data;
        let tx_id = (d[0] as u32) | ((d[1] as u32) << 8);
        let op = d[2];
        let rid = d[3];
        let Some(node) = nodes.dm.get_mut(&tx_id) else {
            return Vec::new();
        };
        if op == 0x33 {
            let raw_val = match node.regs.get(&rid).cloned().unwrap_or(SimReg::Float(0.0)) {
                SimReg::Float(v) => v.to_le_bytes(),
                SimReg::U32(v) => v.to_le_bytes(),
            };
            let mut resp = vec![(tx_id & 0xFF) as u8, ((tx_id >> 8) & 0xFF) as u8, 0x33, rid];
            resp.extend_from_slice(&raw_val);
            return vec![CanFrame::rx(node.rx_id, resp, false, false)];
        }
        if op == 0x55 && d.len() == 8 {
            let is_float = matches!(node.regs.get(&rid), None | Some(SimReg::Float(_)));
            if is_float {
                let v = f32::from_le_bytes([d[4], d[5], d[6], d[7]]);
                node.regs.insert(rid, SimReg::Float(v));
                match rid {
                    0x15 => node.p_max = v as f64,
                    0x16 => node.v_max = v as f64,
                    0x17 => node.t_max = v as f64,
                    _ => {}
                }
            } else {
                let v = u32::from_le_bytes([d[4], d[5], d[6], d[7]]);
                node.regs.insert(rid, SimReg::U32(v));
                if rid == 0x0A {
                    node.ctrl_mode = v;
                }
            }
            return vec![CanFrame::rx(node.rx_id, d.clone(), false, false)];
        }
        if op == 0xAA && rid == 0x01 {
            let resp = vec![(tx_id & 0xFF) as u8, ((tx_id >> 8) & 0xFF) as u8, 0xAA, 0x01, 0, 0, 0, 0];
            return vec![CanFrame::rx(node.rx_id, resp, false, false)];
        }
        Vec::new()
    }

    fn handle_dm_ctrl(nodes: &mut SimNodes, frame: &CanFrame) -> Vec<CanFrame> {
        let base_id = frame.can_id & 0xFF;
        let mode_offset = frame.can_id & 0xF00;
        let Some(node) = nodes.dm.get_mut(&base_id) else {
            return Vec::new();
        };
        let d = &frame.data;
        if d.len() == 8 && d[..7] == [0xFF; 7] {
            match d[7] {
                0xFC => node.enabled = true,
                0xFD => {
                    node.enabled = false;
                    node.torque = 0.0;
                }
                0xFE => {
                    node.pos = 0.0;
                    node.target_pos = 0.0;
                }
                _ => {}
            }
            return vec![node.pack_feedback()];
        }
        if mode_offset == 0x000 && d.len() == 8 {
            let p_u = ((d[0] as u32) << 8) | (d[1] as u32);
            let v_u = ((d[2] as u32) << 4) | ((d[3] as u32) >> 4);
            let kp_u = (((d[3] & 0x0F) as u32) << 8) | (d[4] as u32);
            let kd_u = ((d[5] as u32) << 4) | ((d[6] as u32) >> 4);
            let t_u = (((d[6] & 0x0F) as u32) << 8) | (d[7] as u32);
            node.ctrl_mode = 1;
            node.target_pos = sim_u2f(p_u, -node.p_max, node.p_max, 16);
            node.target_vel = sim_u2f(v_u, -node.v_max, node.v_max, 12);
            node.target_kp = sim_u2f(kp_u, 0.0, 500.0, 12);
            node.target_kd = sim_u2f(kd_u, 0.0, 5.0, 12);
            node.target_tau = sim_u2f(t_u, -node.t_max, node.t_max, 12);
            return vec![node.pack_feedback()];
        }
        if mode_offset == 0x100 && d.len() == 8 {
            node.ctrl_mode = 2;
            node.target_pos = f32::from_le_bytes([d[0], d[1], d[2], d[3]]) as f64;
            node.target_vel = f32::from_le_bytes([d[4], d[5], d[6], d[7]]) as f64;
            return vec![node.pack_feedback()];
        }
        if mode_offset == 0x200 && d.len() >= 4 {
            node.ctrl_mode = 3;
            node.target_vel = f32::from_le_bytes([d[0], d[1], d[2], d[3]]) as f64;
            return vec![node.pack_feedback()];
        }
        if mode_offset == 0x300 && d.len() == 8 {
            node.ctrl_mode = 4;
            node.target_pos = f32::from_le_bytes([d[0], d[1], d[2], d[3]]) as f64;
            node.target_vel = (u16::from_le_bytes([d[4], d[5]]) as f64) / 100.0;
            return vec![node.pack_feedback()];
        }
        Vec::new()
    }

    fn handle_dji_group(nodes: &mut SimNodes, frame: &CanFrame) {
        if frame.can_id != 0x200 || frame.data.len() < 8 {
            return;
        }
        for slot in 0..4usize {
            let cmd = i16::from_be_bytes([frame.data[slot * 2], frame.data[slot * 2 + 1]]);
            if let Some(node) = nodes.dji.get_mut(&((slot + 1) as u32)) {
                node.cmd_raw = cmd;
            }
        }
    }

    fn handle_rs(nodes: &mut SimNodes, frame: &CanFrame) -> Vec<CanFrame> {
        let comm_type = ((frame.can_id >> 24) & 0x1F) as u8;
        let target_id = frame.can_id & 0xFF;
        let Some(node) = nodes.rs.get_mut(&target_id) else {
            return Vec::new();
        };
        let d = &frame.data;
        match comm_type {
            0x00 => {
                let ext_id = (node.motor_id << 8) | 0xFE;
                vec![CanFrame::rx(ext_id, vec![1, 2, 3, 4, 5, 6, 7, 8], true, false)]
            }
            0x03 => {
                node.enabled = true;
                vec![node.pack_feedback()]
            }
            0x04 => {
                node.enabled = false;
                node.torque = 0.0;
                vec![node.pack_feedback()]
            }
            0x06 => {
                node.pos = 0.0;
                node.target_pos = 0.0;
                vec![node.pack_feedback()]
            }
            0x01 if d.len() == 8 => {
                let t_u = (frame.can_id >> 8) & 0xFFFF;
                let p_u = u16::from_be_bytes([d[0], d[1]]) as u32;
                let v_u = u16::from_be_bytes([d[2], d[3]]) as u32;
                let kp_u = u16::from_be_bytes([d[4], d[5]]) as u32;
                let kd_u = u16::from_be_bytes([d[6], d[7]]) as u32;
                node.run_mode = 0;
                node.target_tau = sim_u2f(t_u, -node.t_max, node.t_max, 16);
                node.target_pos = sim_u2f(p_u, -node.p_max, node.p_max, 16);
                node.target_vel = sim_u2f(v_u, -node.v_max, node.v_max, 16);
                node.target_kp = sim_u2f(kp_u, 0.0, 500.0, 16);
                node.target_kd = sim_u2f(kd_u, 0.0, 5.0, 16);
                vec![node.pack_feedback()]
            }
            0x11 if d.len() >= 2 => {
                let idx = u16::from_le_bytes([d[0], d[1]]);
                let val_bytes = if idx == 0x7005 {
                    [node.run_mode, 0, 0, 0]
                } else {
                    let v = if idx == 0x701C { node.vbus } else { node.pos };
                    (v as f32).to_le_bytes()
                };
                let ext_id = (0x11 << 24) | (node.motor_id << 8) | node.master_id;
                let idx_le = idx.to_le_bytes();
                let mut resp = vec![idx_le[0], idx_le[1], 0, 0];
                resp.extend_from_slice(&val_bytes);
                vec![CanFrame::rx(ext_id, resp, true, false)]
            }
            0x12 if d.len() == 8 => {
                let idx = u16::from_le_bytes([d[0], d[1]]);
                match idx {
                    0x7005 => node.run_mode = d[4],
                    0x7016 => node.target_pos = f32::from_le_bytes([d[4], d[5], d[6], d[7]]) as f64,
                    0x700A => node.target_vel = f32::from_le_bytes([d[4], d[5], d[6], d[7]]) as f64,
                    0x7006 => node.target_tau = (f32::from_le_bytes([d[4], d[5], d[6], d[7]]) as f64) * 0.8,
                    _ => {}
                }
                vec![node.pack_feedback()]
            }
            _ => Vec::new(),
        }
    }
}

impl CanTransport for SimCanTransport {
    fn open(&self, _port: &str, _can_baudrate: u32, _serial_baudrate: u32) -> Result<(), String> {
        self.close();
        *self.nodes.lock().unwrap() = SimNodes::new();
        self.stop.store(false, Ordering::SeqCst);
        self.connected.store(true, Ordering::SeqCst);

        let stop = Arc::clone(&self.stop);
        let nodes = Arc::clone(&self.nodes);
        let rx_cb = Arc::clone(&self.rx_cb);
        let handle = thread::Builder::new()
            .name("sim-can-bus".to_string())
            .spawn(move || {
                let dt = 0.02f64;
                while !stop.load(Ordering::Relaxed) {
                    let mut emitted = Vec::new();
                    {
                        let mut guard = nodes.lock().unwrap();
                        for node in guard.dm.values_mut() {
                            if node.enabled {
                                let tau = match node.ctrl_mode {
                                    1 => {
                                        node.target_kp * (node.target_pos - node.pos)
                                            + node.target_kd * (node.target_vel - node.vel)
                                            + node.target_tau
                                    }
                                    2 | 4 => {
                                        let err = node.target_pos - node.pos;
                                        let v_lim = node.target_vel.abs().max(0.5);
                                        let v_ref = (err * 6.0).clamp(-v_lim, v_lim);
                                        (v_ref - node.vel) * 2.5
                                    }
                                    _ => (node.target_vel - node.vel) * 2.0,
                                }
                                .clamp(-node.t_max, node.t_max);
                                node.torque = tau;
                                let acc = (tau - 0.15 * node.vel) / 0.03;
                                node.vel = (node.vel + acc * dt).clamp(-node.v_max, node.v_max);
                                node.pos = (node.pos + node.vel * dt).clamp(-node.p_max, node.p_max);
                            } else {
                                node.torque = 0.0;
                                node.vel *= 0.88;
                                node.pos += node.vel * dt;
                            }
                            node.mos_temp = 31.0 + node.torque.abs() * 0.6;
                            node.rotor_temp = 33.0 + node.torque.abs() * 0.9;
                        }

                        for dji in guard.dji.values_mut() {
                            let cur_a = (dji.cmd_raw as f64 / 16384.0) * 20.0;
                            let acc = (cur_a * 0.6 - 0.08 * dji.vel_rad_s) / 0.02;
                            dji.vel_rad_s += acc * dt;
                            dji.pos_rad += dji.vel_rad_s * dt;
                            let wrapped = dji.pos_rad.rem_euclid(TAU);
                            let ecd = (((wrapped / TAU) * 8192.0) as u16) % 8192;
                            let rpm = ((dji.vel_rad_s * 60.0 / TAU).clamp(-32000.0, 32000.0)) as i16;
                            let raw_curr = dji.cmd_raw.clamp(-16384, 16384);
                            let mut payload = Vec::with_capacity(8);
                            payload.extend_from_slice(&ecd.to_be_bytes());
                            payload.extend_from_slice(&rpm.to_be_bytes());
                            payload.extend_from_slice(&raw_curr.to_be_bytes());
                            payload.push(dji.temp_c);
                            payload.push(0);
                            emitted.push(CanFrame::rx(dji.rx_id, payload, false, false));
                        }

                        for rs in guard.rs.values_mut() {
                            if rs.enabled {
                                let tau = match rs.run_mode {
                                    0 => {
                                        rs.target_kp * (rs.target_pos - rs.pos)
                                            + rs.target_kd * (rs.target_vel - rs.vel)
                                            + rs.target_tau
                                    }
                                    1 | 5 => (rs.target_pos - rs.pos) * 18.0 - rs.vel * 1.5,
                                    2 => (rs.target_vel - rs.vel) * 2.5,
                                    _ => rs.target_tau,
                                }
                                .clamp(-rs.t_max, rs.t_max);
                                rs.torque = tau;
                                rs.vel = (rs.vel + (tau - 0.12 * rs.vel) / 0.03 * dt).clamp(-rs.v_max, rs.v_max);
                                rs.pos = (rs.pos + rs.vel * dt).clamp(-rs.p_max, rs.p_max);
                            } else {
                                rs.torque = 0.0;
                                rs.vel *= 0.88;
                                rs.pos += rs.vel * dt;
                            }
                        }
                    }
                    for f in emitted {
                        rx_cb(f);
                    }
                    thread::sleep(Duration::from_millis(20));
                }
            })
            .map_err(|e| format!("启动仿真线程失败：{}", e))?;
        *self.sim_thread.lock().unwrap() = Some(handle);
        Ok(())
    }

    fn close(&self) {
        self.connected.store(false, Ordering::SeqCst);
        self.stop.store(true, Ordering::SeqCst);
        if let Some(h) = self.sim_thread.lock().unwrap().take() {
            let _ = h.join();
        }
    }

    fn send(&self, frame: &CanFrame) -> bool {
        if !self.connected.load(Ordering::Relaxed) {
            return false;
        }
        let replies = {
            let mut guard = self.nodes.lock().unwrap();
            if frame.is_ext {
                Self::handle_rs(&mut guard, frame)
            } else if frame.can_id == 0x7FF && frame.data.len() >= 4 {
                Self::handle_dm_param(&mut guard, frame)
            } else if matches!(frame.can_id, 0x200 | 0x1FF | 0x2FF | 0x1FE | 0x2FE) && frame.data.len() == 8 {
                Self::handle_dji_group(&mut guard, frame);
                Vec::new()
            } else {
                Self::handle_dm_ctrl(&mut guard, frame)
            }
        };
        for rep in replies {
            (self.rx_cb)(rep);
        }
        true
    }

    fn is_connected(&self) -> bool {
        self.connected.load(Ordering::Relaxed)
    }
}

pub fn create_transport(kind: AdapterKind, rx_cb: FrameCallback) -> Arc<dyn CanTransport> {
    match kind {
        AdapterKind::Simulator => Arc::new(SimCanTransport::new(rx_cb)),
        AdapterKind::DamiaoUsb2Can => Arc::new(DamiaoUsb2CanTransport::new(rx_cb)),
        AdapterKind::Slcan => Arc::new(SlcanTransport::new(rx_cb)),
        AdapterKind::GsUsb => Arc::new(GsUsbTransport::new(rx_cb)),
    }
}
