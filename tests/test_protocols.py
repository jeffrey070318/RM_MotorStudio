"""多品牌电机协议编解码与仿真管理器集成测试。"""

import math
import struct
import time

from core.can_types import AdapterKind, CANFrame, ControlCommand, ControlMode, MotorState
from core.manager import MotorManager
from core.presets import make_config_from_preset
from core.protocols import (
    bm_parse_feedback,
    dji_parse_feedback,
    dm_pack_mit,
    dm_parse_feedback,
    ht04_parse_feedback,
    lk_parse_feedback,
    rs_pack_motion,
    rs_parse_feedback,
)


def test_dm_mit_and_feedback_parse() -> None:
    cfg = make_config_from_preset("dm_4310", uid="dm1", tx_id=0x01, rx_id=0x11)
    frame = dm_pack_mit(cfg, pos=1.0, vel=2.0, kp=25.0, kd=1.2, torque=0.5)
    assert frame.can_id == 0x01
    assert len(frame.data) == 8

    # 模拟达妙状态=0x1(使能), p=0(0x8000), v=0(0x800), t=0(0x800), mos=35, rotor=38
    st = MotorState()
    rx = CANFrame(can_id=0x11, data=bytes((0x11, 0x80, 0x00, 0x80, 0x08, 0x00, 35, 38)))
    ok, param = dm_parse_feedback(cfg, st, rx)
    assert ok and param is None
    assert st.enabled and not st.has_fault
    assert abs(st.pos_rad) < 0.01
    assert st.mos_temp_c == 35.0 and st.rotor_temp_c == 38.0


def test_dji_multi_turn_and_zero_offset() -> None:
    cfg = make_config_from_preset("dji_m3508", uid="dji1", tx_id=1, rx_id=0x201)
    st = MotorState()
    # 跨过 8191 -> 100 应累计 +1 圈
    f1 = CANFrame(can_id=0x201, data=struct.pack(">HhhBB", 8100, 600, 819, 32, 0))
    f2 = CANFrame(can_id=0x201, data=struct.pack(">HhhBB", 100, 600, 819, 32, 0))
    assert dji_parse_feedback(cfg, st, f1)
    assert dji_parse_feedback(cfg, st, f2)
    assert st.rounds == 1
    assert abs(st.current_a - 1.0) < 0.02
    assert st.mos_temp_c == 32.0


def test_robstride_lk_bm_ht04_parse() -> None:
    rs_cfg = make_config_from_preset("rs_01", uid="rs1", tx_id=0x7F, rx_id=0x7F)
    tx_rs = rs_pack_motion(rs_cfg, pos=0.5, vel=0.0, kp=20.0, kd=1.0, torque=0.0)
    assert tx_rs.is_ext and ((tx_rs.can_id >> 24) & 0x1F) == 0x01
    rs_st = MotorState()
    rx_rs = CANFrame(
        can_id=(0x02 << 24) | (2 << 22) | (0x7F << 8) | 0xFD,
        data=struct.pack(">HHHH", 32768, 32768, 32768, 320),
        is_ext=True,
    )
    ok, _ = rs_parse_feedback(rs_cfg, rs_st, rx_rs)
    assert ok and rs_st.enabled and abs(rs_st.mos_temp_c - 32.0) < 0.2

    lk_cfg = make_config_from_preset("lk_mf9025", uid="lk1", tx_id=1, rx_id=0x141)
    lk_st = MotorState()
    rx_lk = CANFrame(can_id=0x141, data=struct.pack("<BbhhH", 0xA1, 30, 1024, 180, 16384))
    assert lk_parse_feedback(lk_cfg, lk_st, rx_lk)
    assert abs(lk_st.angle_rad - math.pi / 2) < 0.02 if hasattr(lk_st, "angle_rad") else abs(lk_st.pos_rad - math.pi / 2) < 0.02

    bm_cfg = make_config_from_preset("bm_m1502d", uid="bm1", tx_id=1, rx_id=0x97)
    bm_st = MotorState()
    rx_bm = CANFrame(can_id=0x97, data=struct.pack(">hhHBB", 600, 0, 16384, 0, 0x0A))
    assert bm_parse_feedback(bm_cfg, bm_st, rx_bm)
    assert bm_st.enabled and abs(bm_st.pos_rad - math.pi) < 0.02

    ht_cfg = make_config_from_preset("ht04", uid="ht1", tx_id=0x01, rx_id=0x00)
    ht_st = MotorState()
    rx_ht = CANFrame(can_id=0x00, data=bytes((0x01, 0x80, 0x00, 0x80, 0x08, 0x00)))
    assert ht04_parse_feedback(ht_cfg, ht_st, rx_ht)
    assert abs(ht_st.pos_rad) < 0.02


def test_manager_simulator_end_to_end() -> None:
    mgr = MotorManager()
    try:
        mgr.connect(AdapterKind.SIMULATOR)
        time.sleep(0.1)
        motors = mgr.list_motors()
        assert len(motors) == 4

        # 测试达妙使能 + 位置跟踪 + 硬件标零 + 读参数 + 急停
        uid = "sim_dm4310"
        assert mgr.enable_motor(uid)
        time.sleep(0.05)
        rec = mgr.get_motor(uid)
        assert rec is not None and rec.state.enabled

        cmd = ControlCommand(mode=ControlMode.POSITION, target_pos_rad=1.0, vel_limit_rad_s=5.0)
        mgr.set_command(uid, cmd, streaming=True, send_once=True)
        time.sleep(0.35)
        assert rec.state.pos_rad > 0.55

        ok, _ = mgr.zero_motor(uid, hardware_zero=True)
        assert ok
        time.sleep(0.05)
        assert abs(rec.state.pos_rad) < 0.05 and not rec.state.enabled

        assert mgr.read_all_params(uid)
        time.sleep(0.18)
        assert 0x15 in rec.params and abs(float(rec.params[0x15]) - 12.5) < 0.01

        mgr.emergency_stop_all()
        time.sleep(0.05)
        for m in mgr.list_motors():
            assert not m.streaming
    finally:
        mgr.disconnect()
