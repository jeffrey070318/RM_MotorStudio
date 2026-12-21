//! 协议编解码、传输封包与仿真管理器集成测试（对齐 Python tests/test_protocols & test_transport）。

use rm_motor_studio_lib::core::can_types::{
    AdapterKind, CanFrame, ControlCommand, ControlMode, MotorState, WaveGenConfig, WaveShape,
};
use rm_motor_studio_lib::core::manager::MotorManager;
use rm_motor_studio_lib::core::presets::make_config_from_preset;
use rm_motor_studio_lib::core::protocols::{
    bm_parse_feedback, dji_parse_feedback, dm_pack_mit, dm_parse_feedback, ht04_parse_feedback,
    lk_parse_feedback, rs_pack_motion, rs_parse_feedback,
};
use rm_motor_studio_lib::core::transport::{
    compute_gs_usb_bittiming, decode_gs_usb_frame, encode_dm_usb2can_baud, encode_dm_usb2can_tx,
    encode_gs_usb_frame, encode_slcan_tx, parse_dm_usb2can_stream, parse_slcan_line,
};
use std::f64::consts::PI;
use std::thread;
use std::time::Duration;

#[test]
fn test_dm_mit_and_feedback_parse() {
    let cfg = make_config_from_preset("dm_4310", "dm1", None, Some(0x01), Some(0x11), None).unwrap();
    let frame = dm_pack_mit(&cfg, 1.0, 2.0, 25.0, 1.2, 0.5);
    assert_eq!(frame.can_id, 0x01);
    assert_eq!(frame.data.len(), 8);

    let mut st = MotorState::default();
    let rx = CanFrame::rx(0x11, vec![0x11, 0x80, 0x00, 0x80, 0x08, 0x00, 35, 38], false, false);
    let (ok, param) = dm_parse_feedback(&cfg, &mut st, &rx);
    assert!(ok && param.is_none());
    assert!(st.enabled && !st.has_fault);
    assert!(st.pos_rad.abs() < 0.01);
    assert_eq!(st.mos_temp_c, 35.0);
    assert_eq!(st.rotor_temp_c, 38.0);
}

#[test]
fn test_dji_multi_turn_and_zero_offset() {
    let cfg = make_config_from_preset("dji_m3508", "dji1", None, Some(1), Some(0x201), None).unwrap();
    let mut st = MotorState::default();
    let pack = |ecd: u16, rpm: i16, curr: i16, temp: u8| {
        let mut d = Vec::with_capacity(8);
        d.extend_from_slice(&ecd.to_be_bytes());
        d.extend_from_slice(&rpm.to_be_bytes());
        d.extend_from_slice(&curr.to_be_bytes());
        d.push(temp);
        d.push(0);
        CanFrame::rx(0x201, d, false, false)
    };
    assert!(dji_parse_feedback(&cfg, &mut st, &pack(8100, 600, 819, 32)));
    assert!(dji_parse_feedback(&cfg, &mut st, &pack(100, 600, 819, 32)));
    assert_eq!(st.rounds, 1);
    assert!((st.current_a - 1.0).abs() < 0.02);
    assert_eq!(st.mos_temp_c, 32.0);
}

#[test]
fn test_robstride_lk_bm_ht04_parse() {
    let rs_cfg = make_config_from_preset("rs_01", "rs1", None, Some(0x7F), Some(0x7F), None).unwrap();
    let tx_rs = rs_pack_motion(&rs_cfg, 0.5, 0.0, 20.0, 1.0, 0.0);
    assert!(tx_rs.is_ext && ((tx_rs.can_id >> 24) & 0x1F) == 0x01);
    let mut rs_st = MotorState::default();
    let mut rs_data = Vec::new();
    for v in [32768u16, 32768, 32768, 320] {
        rs_data.extend_from_slice(&v.to_be_bytes());
    }
    let rx_rs = CanFrame::rx((0x02 << 24) | (2 << 22) | (0x7F << 8) | 0xFD, rs_data, true, false);
    let (ok, _) = rs_parse_feedback(&rs_cfg, &mut rs_st, &rx_rs);
    assert!(ok && rs_st.enabled && (rs_st.mos_temp_c - 32.0).abs() < 0.2);

    let lk_cfg = make_config_from_preset("lk_mf9025", "lk1", None, Some(1), Some(0x141), None).unwrap();
    let mut lk_st = MotorState::default();
    let mut lk_data = vec![0xA1u8, 30u8];
    lk_data.extend_from_slice(&1024i16.to_le_bytes());
    lk_data.extend_from_slice(&180i16.to_le_bytes());
    lk_data.extend_from_slice(&16384u16.to_le_bytes());
    assert!(lk_parse_feedback(&lk_cfg, &mut lk_st, &CanFrame::rx(0x141, lk_data, false, false)));
    assert!((lk_st.pos_rad - PI / 2.0).abs() < 0.02);

    let bm_cfg = make_config_from_preset("bm_m1502d", "bm1", None, Some(1), Some(0x97), None).unwrap();
    let mut bm_st = MotorState::default();
    let mut bm_data = Vec::new();
    bm_data.extend_from_slice(&600i16.to_be_bytes());
    bm_data.extend_from_slice(&0i16.to_be_bytes());
    bm_data.extend_from_slice(&16384u16.to_be_bytes());
    bm_data.push(0);
    bm_data.push(0x0A);
    assert!(bm_parse_feedback(&bm_cfg, &mut bm_st, &CanFrame::rx(0x97, bm_data, false, false)));
    assert!(bm_st.enabled && (bm_st.pos_rad - PI).abs() < 0.02);

    let ht_cfg = make_config_from_preset("ht04", "ht1", None, Some(0x01), Some(0x00), None).unwrap();
    let mut ht_st = MotorState::default();
    assert!(ht04_parse_feedback(
        &ht_cfg,
        &mut ht_st,
        &CanFrame::rx(0x00, vec![0x01, 0x80, 0x00, 0x80, 0x08, 0x00], false, false)
    ));
    assert!(ht_st.pos_rad.abs() < 0.02);
}

#[test]
fn test_dm_usb2can_and_slcan_and_gs_usb_framing() {
    let std_frame = CanFrame::tx(0x01, vec![0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFC], false);
    let raw = encode_dm_usb2can_tx(&std_frame, true);
    assert_eq!(raw.len(), 30);
    assert_eq!(&raw[0..4], &[0x55, 0xAA, 0x1E, 0x01]);
    assert_eq!(raw[12], 0x00);
    assert_eq!(u32::from_le_bytes([raw[13], raw[14], raw[15], raw[16]]), 0x01);
    assert_eq!(raw[18], 8);
    assert_eq!(&raw[21..29], std_frame.data.as_slice());

    assert_eq!(encode_dm_usb2can_baud(1_000_000), [0x55, 0x05, 0x00, 0xAA, 0x55]);
    assert_eq!(encode_dm_usb2can_baud(500_000), [0x55, 0x05, 0x03, 0xAA, 0x55]);

    // 流式重同步 + 过滤非 0x11 心跳帧 + 半帧续接
    let mut heartbeat = vec![0xAA, 0x00, 0x08];
    heartbeat.extend_from_slice(&0u32.to_le_bytes());
    heartbeat.extend_from_slice(&[0u8; 8]);
    heartbeat.push(0x55);

    let mut std_rx = vec![0xAA, 0x11, 0x08];
    std_rx.extend_from_slice(&0x201u32.to_le_bytes());
    std_rx.extend_from_slice(&[0, 1, 2, 3, 4, 5, 6, 7]);
    std_rx.push(0x55);

    let mut ext_rx = vec![0xAA, 0x11, 0x48];
    ext_rx.extend_from_slice(&0x0200_7FFDu32.to_le_bytes());
    ext_rx.extend_from_slice(&[10, 11, 12, 13, 14, 15, 16, 17]);
    ext_rx.push(0x55);

    let mut buf = vec![0x12, 0x34];
    buf.extend_from_slice(&heartbeat);
    buf.extend_from_slice(&std_rx);
    buf.extend_from_slice(&ext_rx[..5]);

    let f1 = parse_dm_usb2can_stream(&mut buf);
    assert_eq!(f1.len(), 1);
    assert_eq!(f1[0].can_id, 0x201);
    assert!(!f1[0].is_ext);

    buf.extend_from_slice(&ext_rx[5..]);
    let f2 = parse_dm_usb2can_stream(&mut buf);
    assert_eq!(f2.len(), 1);
    assert!(f2[0].is_ext);
    assert_eq!(f2[0].can_id, 0x0200_7FFD);

    // SLCAN 往返
    let sl_std = CanFrame::tx(0x1FF, vec![0x01, 0x02, 0x03, 0x04], false);
    let enc = encode_slcan_tx(&sl_std);
    assert_eq!(enc, b"t1FF401020304\r");
    let dec = parse_slcan_line(&enc[..enc.len() - 1]).unwrap();
    assert_eq!(dec.can_id, 0x1FF);
    assert_eq!(dec.data, vec![0x01, 0x02, 0x03, 0x04]);

    let sl_ext = CanFrame::tx(0x0300_FD7F, vec![0xAA, 0x55], true);
    let enc_ext = encode_slcan_tx(&sl_ext);
    assert_eq!(enc_ext, b"T0300FD7F2AA55\r");
    let dec_ext = parse_slcan_line(&enc_ext[..enc_ext.len() - 1]).unwrap();
    assert!(dec_ext.is_ext && dec_ext.can_id == 0x0300_FD7F);

    // GS_USB 帧编解码与位定时
    let bt = compute_gs_usb_bittiming(48_000_000, 1_000_000, 16, 8, 1, 1024).unwrap();
    let tq = 1 + bt.prop_seg + bt.phase_seg1 + bt.phase_seg2;
    assert_eq!(48_000_000 / (bt.brp * tq), 1_000_000);
    let mut gs = encode_gs_usb_frame(&sl_ext);
    assert!(decode_gs_usb_frame(&gs).is_none()); // TX echo 应被忽略
    gs[0..4].copy_from_slice(&0xFFFF_FFFFu32.to_le_bytes());
    let gs_rx = decode_gs_usb_frame(&gs).unwrap();
    assert!(gs_rx.is_ext && gs_rx.can_id == 0x0300_FD7F && gs_rx.data == vec![0xAA, 0x55]);
}

#[test]
fn test_manager_simulator_end_to_end() {
    let mgr = MotorManager::new();
    mgr.set_safety_scale(1.0);
    mgr.connect(AdapterKind::Simulator, "SIM", 1_000_000, 921_600).unwrap();
    thread::sleep(Duration::from_millis(100));
    assert_eq!(mgr.list_motors().len(), 4);

    let uid = "sim_dm4310";
    assert!(mgr.enable_motor(uid));
    thread::sleep(Duration::from_millis(50));
    assert!(mgr.get_motor(uid).unwrap().state.enabled);

    let cmd = ControlCommand {
        mode: ControlMode::Position,
        target_pos_rad: 1.0,
        vel_limit_rad_s: 5.0,
        ..Default::default()
    };
    assert!(mgr.set_command(uid, cmd, true, true));
    thread::sleep(Duration::from_millis(350));
    assert!(mgr.get_motor(uid).unwrap().state.pos_rad > 0.55);

    let (ok, _) = mgr.zero_motor(uid, true);
    assert!(ok);
    thread::sleep(Duration::from_millis(50));
    let rec = mgr.get_motor(uid).unwrap();
    assert!(rec.state.pos_rad.abs() < 0.05 && !rec.state.enabled);

    assert!(mgr.read_all_params(uid));
    thread::sleep(Duration::from_millis(180));
    let pmax = mgr.get_motor(uid).unwrap().params.get(&0x15).copied().unwrap();
    assert!((pmax - 12.5).abs() < 0.01);

    mgr.emergency_stop_all();
    thread::sleep(Duration::from_millis(50));
    for m in mgr.list_motors() {
        assert!(!m.streaming);
        assert!(!m.wave_gen.enabled);
    }
    mgr.disconnect();
}

#[test]
fn test_wave_generator_and_config_roundtrip() {
    let sine = WaveGenConfig {
        enabled: true,
        shape: WaveShape::Sine,
        mode: ControlMode::Position,
        amplitude: 2.0,
        offset: 0.5,
        freq_hz: 1.0,
    };
    assert!((sine.evaluate(0.0) - 0.5).abs() < 1e-6);
    assert!((sine.evaluate(0.25) - 2.5).abs() < 1e-6);
    assert!((sine.evaluate(0.75) - (-1.5)).abs() < 1e-6);

    let sq = WaveGenConfig { shape: WaveShape::Square, ..sine.clone() };
    assert!((sq.evaluate(0.1) - 2.5).abs() < 1e-6);
    assert!((sq.evaluate(0.6) - (-1.5)).abs() < 1e-6);

    let tri = WaveGenConfig { shape: WaveShape::Triangle, ..sine };
    assert!((tri.evaluate(0.25) - 2.5).abs() < 1e-6);
    assert!((tri.evaluate(0.75) - (-1.5)).abs() < 1e-6);

    let mgr = MotorManager::new();
    let cfg = make_config_from_preset("dm_4310", "rig_1", Some("Arm #1"), Some(1), Some(0x11), None).unwrap();
    mgr.add_motor(cfg.clone());
    let exported = mgr.export_configs();
    assert_eq!(exported.len(), 1);
    mgr.remove_motor("rig_1");
    assert_eq!(mgr.list_motors().len(), 0);
    assert_eq!(mgr.import_configs(exported), 1);
    assert_eq!(mgr.get_motor("rig_1").unwrap().config.name, "Arm #1");
}

#[test]
fn test_semver_update_comparison() {
    use rm_motor_studio_lib::updater::is_newer_version;
    assert!(is_newer_version("0.6.0", "v0.6.1"));
    assert!(is_newer_version("0.6.3", "v0.6.3.1"));
    assert!(is_newer_version("0.6.3.1", "v0.6.3.2"));
    assert!(is_newer_version("0.6.3.9", "0.6.4"));
    assert!(!is_newer_version("0.6.3.1", "v0.6.3.1"));
    assert!(!is_newer_version("0.6.3.1", "0.6.3"));
}
