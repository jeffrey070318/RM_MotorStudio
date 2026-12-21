"""多电机调度管理器：收发分发、安全限幅、急停全部失能、一键总线扫描与历史波形缓冲。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import struct
import threading
import time

from core.can_types import (
    AdapterKind,
    CANFrame,
    ControlCommand,
    ControlMode,
    MotorBrand,
    MotorConfig,
    MotorState,
)
from core.presets import make_config_from_preset
from core.protocols import (
    DM_PARAM_SPECS,
    ROBSTRIDE_PARAM_SPECS,
    bm_parse_feedback,
    build_control_frame_for_motor,
    clamp,
    compute_soft_closed_loop_current,
    describe_can_frame,
    dji_current_to_raw,
    dji_parse_feedback,
    dji_resolve_group,
    dm_make_param_read,
    dm_make_param_save,
    dm_make_param_write,
    dm_make_special_cmd,
    dm_parse_feedback,
    ht04_parse_feedback,
    lk_make_disable,
    lk_make_enable,
    lk_parse_feedback,
    rs_make_disable,
    rs_make_enable,
    rs_make_ext_id,
    rs_make_param_read,
    rs_make_param_save,
    rs_make_param_write,
    rs_make_set_zero,
    rs_parse_feedback,
)
from core.transport import BaseCanTransport, create_transport


@dataclass
class MotorRecord:
    """管理器内部持有的单电机完整运行时记录。"""

    config: MotorConfig
    state: MotorState = field(default_factory=MotorState)
    command: ControlCommand = field(default_factory=ControlCommand)
    streaming: bool = False  # 是否持续定时发送当前控制目标
    params: dict[int, float | int] = field(default_factory=dict)
    history_t: deque[float] = field(default_factory=lambda: deque(maxlen=600))
    history_pos: deque[float] = field(default_factory=lambda: deque(maxlen=600))
    history_vel: deque[float] = field(default_factory=lambda: deque(maxlen=600))
    history_torque: deque[float] = field(default_factory=lambda: deque(maxlen=600))


class MotorManager:
    """面向 GUI 的线程安全多电机控制与通信总控中心。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._transport: BaseCanTransport | None = None
        self._adapter_kind: AdapterKind = AdapterKind.DAMIAO_USB2CAN
        self._motors: dict[str, MotorRecord] = {}
        self._frame_log: deque[CANFrame] = deque(maxlen=500)
        self._tx_count = 0
        self._rx_count = 0
        self._start_time = time.time()
        self._tx_rate_hz = 50.0
        self._safety_scale = 1.0  # 全局安全限幅比例 [0.2 .. 1.0]
        self._stop_event = threading.Event()
        self._tx_thread: threading.Thread | None = None
        self._scan_frames: list[CANFrame] = []
        self._scanning = False

    # ---------------- 连接管理 ----------------

    @property
    def connected(self) -> bool:
        return self._transport is not None and self._transport.connected

    @property
    def adapter_kind(self) -> AdapterKind:
        return self._adapter_kind

    def stats(self) -> tuple[int, int]:
        with self._lock:
            return self._tx_count, self._rx_count

    def set_safety_scale(self, scale: float) -> None:
        with self._lock:
            self._safety_scale = clamp(scale, 0.1, 1.0)

    def set_tx_rate_hz(self, hz: float) -> None:
        with self._lock:
            self._tx_rate_hz = clamp(hz, 5.0, 200.0)

    def connect(
        self,
        kind: AdapterKind,
        port: str = "",
        can_baudrate: int = 1000000,
        serial_baudrate: int = 921600,
    ) -> None:
        self.disconnect()
        transport = create_transport(kind)
        transport.set_rx_callback(self._on_rx_frame)
        transport.open(port=port, can_baudrate=can_baudrate, serial_baudrate=serial_baudrate)
        with self._lock:
            self._transport = transport
            self._adapter_kind = kind
            self._start_time = time.time()
            self._stop_event.clear()
        self._tx_thread = threading.Thread(target=self._tx_loop, name="motor-ctrl-loop", daemon=True)
        self._tx_thread.start()

        # 仿真演示模式首次连接时自动预置 4 台典型电机
        if kind == AdapterKind.SIMULATOR and not self._motors:
            self.add_motor(make_config_from_preset("dm_4310", uid="sim_dm4310", name="DM-J4310 #1", tx_id=0x01, rx_id=0x11))
            self.add_motor(make_config_from_preset("dm_8009", uid="sim_dm8009", name="DM-J8009 #2", tx_id=0x02, rx_id=0x12))
            self.add_motor(make_config_from_preset("dji_m3508", uid="sim_m3508", name="M3508 #1", tx_id=1, rx_id=0x201))
            self.add_motor(make_config_from_preset("rs_01", uid="sim_rs01", name="RS01 #127", tx_id=0x7F, rx_id=0x7F))
            # 触发一次无害的失能回读以唤醒达妙与灵足状态显示
            for uid in ("sim_dm4310", "sim_dm8009", "sim_rs01"):
                self.disable_motor(uid)

    def disconnect(self) -> None:
        self.emergency_stop_all()
        self._stop_event.set()
        if self._tx_thread is not None and self._tx_thread.is_alive():
            self._tx_thread.join(timeout=0.3)
        self._tx_thread = None
        if self._transport is not None:
            self._transport.set_rx_callback(None)
            self._transport.close()
            self._transport = None

    # ---------------- 电机列表管理 ----------------

    def add_motor(self, cfg: MotorConfig) -> str:
        with self._lock:
            self._motors[cfg.uid] = MotorRecord(config=cfg)
        return cfg.uid

    def remove_motor(self, uid: str) -> None:
        with self._lock:
            self._motors.pop(uid, None)

    def list_motors(self) -> list[MotorRecord]:
        with self._lock:
            return list(self._motors.values())

    def get_motor(self, uid: str) -> MotorRecord | None:
        with self._lock:
            return self._motors.get(uid)

    def clear_history(self, uid: str | None = None) -> None:
        with self._lock:
            targets = [self._motors[uid]] if (uid and uid in self._motors) else list(self._motors.values())
            for rec in targets:
                rec.history_t.clear()
                rec.history_pos.clear()
                rec.history_vel.clear()
                rec.history_torque.clear()

    # ---------------- 基础发送与日志 ----------------

    def send_raw(self, frame: CANFrame) -> bool:
        transport = self._transport
        if transport is None or not transport.connected:
            return False
        frame.direction = "TX"
        frame.timestamp = time.time()
        if not frame.note:
            frame.note = describe_can_frame(frame)
        ok = transport.send(frame)
        with self._lock:
            if ok:
                self._tx_count += 1
            self._frame_log.append(frame)
        return ok

    def recent_frames(self, limit: int = 200) -> list[CANFrame]:
        with self._lock:
            return list(self._frame_log)[-limit:]

    def clear_frame_log(self) -> None:
        with self._lock:
            self._frame_log.clear()

    # ---------------- 单电机动作（使能 / 失能 / 标零 / 清错 / 控制） ----------------

    def enable_motor(self, uid: str) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            return self.send_raw(dm_make_special_cmd(cfg, 0xFC, rec.command.mode))
        if cfg.brand == MotorBrand.HT04:
            return self.send_raw(dm_make_special_cmd(cfg, 0xFC, ControlMode.MIT))
        if cfg.brand in (MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
            return self.send_raw(rs_make_enable(cfg))
        if cfg.brand == MotorBrand.LK:
            rec.state.enabled = True
            return self.send_raw(lk_make_enable(cfg))
        if cfg.brand == MotorBrand.DJI:
            with self._lock:
                rec.state.enabled = True
                rec.state.state_text = "运行中"
            return True
        if cfg.brand == MotorBrand.BM:
            modes = bytearray([0x0A] * 8)
            rec.state.enabled = True
            return self.send_raw(CANFrame(can_id=0x105, data=bytes(modes), direction="TX"))
        return False

    def disable_motor(self, uid: str) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        with self._lock:
            rec.streaming = False
            rec.command.target_vel_rad_s = 0.0
            rec.command.target_torque_nm = 0.0
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            return self.send_raw(dm_make_special_cmd(cfg, 0xFD, rec.command.mode))
        if cfg.brand == MotorBrand.HT04:
            return self.send_raw(dm_make_special_cmd(cfg, 0xFD, ControlMode.MIT))
        if cfg.brand in (MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
            return self.send_raw(rs_make_disable(cfg, clear_fault=False))
        if cfg.brand == MotorBrand.LK:
            rec.state.enabled = False
            return self.send_raw(lk_make_disable(cfg))
        if cfg.brand == MotorBrand.DJI:
            with self._lock:
                rec.state.enabled = False
                rec.state.state_text = "已失能"
            self._flush_dji_groups()
            return True
        if cfg.brand == MotorBrand.BM:
            rec.state.enabled = False
            return self.send_raw(CANFrame(can_id=0x105, data=bytes([0x09] * 8), direction="TX"))
        return False

    def clear_error(self, uid: str) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            return self.send_raw(dm_make_special_cmd(cfg, 0xFB, rec.command.mode))
        if cfg.brand in (MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
            return self.send_raw(rs_make_disable(cfg, clear_fault=True))
        with self._lock:
            rec.state.has_fault = False
            rec.state.fault_text = "正常"
        return True

    def zero_motor(self, uid: str, hardware_zero: bool = True) -> tuple[bool, str]:
        """安全标零：达妙/灵足/小米/海泰支持先失能再写硬件零点，大疆/瓴控/本末支持软件零点偏置。"""
        rec = self.get_motor(uid)
        if rec is None:
            return False, "未找到该电机"
        cfg = rec.config

        # 标零前强制失能并停流，防止闭环跳变伤人
        self.disable_motor(uid)
        time.sleep(0.03)

        if hardware_zero and cfg.brand in (MotorBrand.DM, MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR, MotorBrand.HT04):
            if cfg.brand == MotorBrand.DM:
                ok = self.send_raw(dm_make_special_cmd(cfg, 0xFE, rec.command.mode))
            elif cfg.brand == MotorBrand.HT04:
                ok = self.send_raw(dm_make_special_cmd(cfg, 0xFE, ControlMode.MIT))
            else:
                ok = self.send_raw(rs_make_set_zero(cfg))
            with self._lock:
                cfg.zero_offset_rad = 0.0
                rec.command.target_pos_rad = 0.0
            time.sleep(0.05)
            # 再次发无害失能帧刷新反馈确认归零
            self.disable_motor(uid)
            return ok, "已写入电机硬件零点（当前位置已归 0°）" if ok else "标零指令发送失败"

        # 软零点：记录当前原始位置作为零偏
        with self._lock:
            cfg.zero_offset_rad = rec.state.raw_pos_rad
            rec.state.pos_rad = 0.0
            rec.command.target_pos_rad = 0.0
        return True, "已记录软件零点偏置（当前位置已归 0°）"

    def set_command(self, uid: str, cmd: ControlCommand, streaming: bool, send_once: bool = True) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        with self._lock:
            rec.command = cmd
            rec.streaming = streaming
        if send_once:
            return self._send_single_motor_ctrl(rec)
        return True

    def emergency_stop_all(self) -> None:
        """全局急停：立即停止全部定时下发并向所有电机广播失能/零输出指令。"""
        with self._lock:
            uids = list(self._motors.keys())
            for rec in self._motors.values():
                rec.streaming = False
                rec.command.mode = ControlMode.IDLE
                rec.command.target_vel_rad_s = 0.0
                rec.command.target_torque_nm = 0.0
        for uid in uids:
            self.disable_motor(uid)

    def enable_all(self) -> None:
        for rec in self.list_motors():
            self.enable_motor(rec.config.uid)

    # ---------------- 参数读写（达妙 0x7FF / 灵足 0x11-0x12） ----------------

    def read_all_params(self, uid: str) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            for spec in DM_PARAM_SPECS:
                self.send_raw(dm_make_param_read(cfg.tx_id, spec.address))
                time.sleep(0.008)
            return True
        if cfg.brand == MotorBrand.ROBSTRIDE and cfg.proto_variant == "private":
            for spec in ROBSTRIDE_PARAM_SPECS:
                self.send_raw(rs_make_param_read(cfg, spec.address))
                time.sleep(0.008)
            return True
        return False

    def write_param(self, uid: str, address: int, value: float | int, value_type: str) -> bool:
        rec = self.get_motor(uid)
        if rec is None:
            return False
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            ok = self.send_raw(dm_make_param_write(cfg.tx_id, address, value, value_type))
            if ok:
                # 同步本地量程避免修改 PMAX/VMAX/TMAX 后显示失真
                if address == 0x15:
                    cfg.limits.pos_max_rad = float(value)
                elif address == 0x16:
                    cfg.limits.vel_max_rad_s = float(value)
                elif address == 0x17:
                    cfg.limits.torque_max_nm = float(value)
            return ok
        if cfg.brand == MotorBrand.ROBSTRIDE and cfg.proto_variant == "private":
            return self.send_raw(rs_make_param_write(cfg, address, value, value_type))
        return False

    def save_params_to_flash(self, uid: str) -> tuple[bool, str]:
        rec = self.get_motor(uid)
        if rec is None:
            return False, "未找到该电机"
        # 手册要求：存 Flash 仅在失能态生效
        self.disable_motor(uid)
        time.sleep(0.03)
        cfg = rec.config
        if cfg.brand == MotorBrand.DM:
            ok = self.send_raw(dm_make_param_save(cfg.tx_id))
            return ok, "已发送达妙参数保存到 Flash 指令（需等待 ~30ms）" if ok else "发送失败"
        if cfg.brand == MotorBrand.ROBSTRIDE and cfg.proto_variant == "private":
            ok = self.send_raw(rs_make_param_save(cfg))
            return ok, "已发送灵足参数掉电保存指令" if ok else "发送失败"
        return False, "当前电机型号不支持通过 CAN 写入 Flash"

    # ---------------- 一键自动扫描总线在线电机 ----------------

    def scan_bus(self, duration_s: float = 0.45) -> list[MotorConfig]:
        """安全扫描 CAN 总线在线电机（仅发失能/查询帧，绝不触发电机转动）。"""
        if not self.connected:
            return []
        with self._lock:
            self._scan_frames.clear()
            self._scanning = True

        # 探测达妙常用 ID 1..8（发无害失能帧 0xFD 触发单次反馈）
        for tx_id in range(1, 9):
            self.send_raw(CANFrame(can_id=tx_id, data=b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF\xFD", direction="TX"))
            time.sleep(0.005)
        # 探测灵足/小米出厂 ID 0x7F 及 1..6（Type 0x00 GET_ID）
        for mid in (0x7F, 1, 2, 3, 4, 5, 6):
            self.send_raw(CANFrame(can_id=rs_make_ext_id(0x00, 0xFD, mid), data=bytes(8), is_ext=True, direction="TX"))
            time.sleep(0.005)
        # 探测瓴控 ID 1..4（0x9C 读状态 2）
        for mid in range(1, 5):
            self.send_raw(CANFrame(can_id=0x140 + mid, data=bytes((0x9C, 0, 0, 0, 0, 0, 0, 0)), direction="TX"))
            time.sleep(0.005)

        time.sleep(max(0.15, duration_s))
        with self._lock:
            self._scanning = False
            captured = list(self._scan_frames)

        found: dict[str, MotorConfig] = {}
        existing_keys = {(r.config.brand, r.config.tx_id, r.config.rx_id) for r in self.list_motors()}

        for f in captured:
            if f.is_ext:
                ctype = (f.can_id >> 24) & 0x1F
                mid = (f.can_id >> 8) & 0xFF
                if ctype in (0x00, 0x02) and mid > 0:
                    key = f"scan_rs_{mid}"
                    if (MotorBrand.ROBSTRIDE, mid, mid) not in existing_keys and key not in found:
                        found[key] = make_config_from_preset("rs_01", uid=key, name=f"扫描-灵足 RS #{mid}", tx_id=mid, rx_id=mid)
                continue

            cid = f.can_id
            if 0x201 <= cid <= 0x208:
                mid = cid - 0x200
                key = f"scan_dji_{mid}"
                if (MotorBrand.DJI, mid, cid) not in existing_keys and key not in found:
                    found[key] = make_config_from_preset("dji_m3508", uid=key, name=f"扫描-大疆电机 #{mid}", tx_id=mid, rx_id=cid)
            elif 0x209 <= cid <= 0x20B:
                mid = cid - 0x204
                key = f"scan_gm6020_{mid}"
                if (MotorBrand.DJI, mid, cid) not in existing_keys and key not in found:
                    found[key] = make_config_from_preset("dji_gm6020_curr", uid=key, name=f"扫描-GM6020 #{mid}", tx_id=mid, rx_id=cid)
            elif 0x141 <= cid <= 0x160:
                mid = cid - 0x140
                key = f"scan_lk_{mid}"
                if (MotorBrand.LK, mid, cid) not in existing_keys and key not in found:
                    found[key] = make_config_from_preset("lk_mf9025", uid=key, name=f"扫描-瓴控 #{mid}", tx_id=mid, rx_id=cid)
            elif 0x97 <= cid <= 0x9E:
                mid = cid - 0x96
                key = f"scan_bm_{mid}"
                if (MotorBrand.BM, mid, cid) not in existing_keys and key not in found:
                    found[key] = make_config_from_preset("bm_m1502d", uid=key, name=f"扫描-本末 #{mid}", tx_id=mid, rx_id=cid)
            elif len(f.data) == 8 and (f.data[0] & 0x0F) in range(1, 16) and cid <= 0x1FF:
                tx_id = f.data[0] & 0x0F
                key = f"scan_dm_{tx_id}_{cid:x}"
                if (MotorBrand.DM, tx_id, cid) not in existing_keys and key not in found:
                    found[key] = make_config_from_preset("dm_4310", uid=key, name=f"扫描-达妙 #{tx_id}", tx_id=tx_id, rx_id=cid)

        added: list[MotorConfig] = []
        for cfg in found.values():
            self.add_motor(cfg)
            added.append(cfg)
        return added

    # ---------------- 内部收发调度 ----------------

    def _on_rx_frame(self, frame: CANFrame) -> None:
        frame.direction = "RX"
        frame.timestamp = time.time()
        frame.note = describe_can_frame(frame)
        with self._lock:
            self._rx_count += 1
            self._frame_log.append(frame)
            if self._scanning:
                self._scan_frames.append(frame)

            rel_t = frame.timestamp - self._start_time
            for rec in self._motors.values():
                cfg = rec.config
                updated = False
                if cfg.brand == MotorBrand.DM:
                    updated, param = dm_parse_feedback(cfg, rec.state, frame)
                    if param is not None:
                        rid, raw4 = param
                        spec = next((s for s in DM_PARAM_SPECS if s.address == rid), None)
                        if spec is not None:
                            val: float | int = (
                                struct.unpack("<f", raw4)[0]
                                if spec.value_type == "float"
                                else struct.unpack("<I", raw4)[0]
                            )
                            rec.params[rid] = val
                            if rid == 0x3C:
                                rec.state.vbus_v = float(val)
                elif cfg.brand == MotorBrand.DJI:
                    updated = dji_parse_feedback(cfg, rec.state, frame)
                elif cfg.brand in (MotorBrand.ROBSTRIDE, MotorBrand.CYBERGEAR):
                    updated, param = rs_parse_feedback(cfg, rec.state, frame)
                    if param is not None:
                        idx, raw4 = param
                        spec = next((s for s in ROBSTRIDE_PARAM_SPECS if s.address == idx), None)
                        if spec is not None:
                            val = raw4[0] if spec.value_type == "uint8" else struct.unpack("<f", raw4)[0]
                            rec.params[idx] = val
                            if idx == 0x701C:
                                rec.state.vbus_v = float(val)
                elif cfg.brand == MotorBrand.LK:
                    updated = lk_parse_feedback(cfg, rec.state, frame)
                elif cfg.brand == MotorBrand.BM:
                    updated = bm_parse_feedback(cfg, rec.state, frame)
                elif cfg.brand == MotorBrand.HT04:
                    updated = ht04_parse_feedback(cfg, rec.state, frame)

                if updated:
                    rec.history_t.append(rel_t)
                    rec.history_pos.append(rec.state.pos_rad)
                    rec.history_vel.append(rec.state.vel_rad_s)
                    rec.history_torque.append(rec.state.torque_nm)

    def _send_single_motor_ctrl(self, rec: MotorRecord) -> bool:
        if rec.config.brand == MotorBrand.DJI:
            self._flush_dji_groups()
            return True
        if rec.config.brand == MotorBrand.BM:
            self._flush_bm_groups()
            return True
        frames = build_control_frame_for_motor(rec.config, rec.state, rec.command, self._safety_scale)
        ok = True
        for f in frames:
            ok = self.send_raw(f) and ok
        return ok

    def _flush_dji_groups(self) -> None:
        groups: dict[int, list[int]] = {}
        with self._lock:
            for rec in self._motors.values():
                if rec.config.brand != MotorBrand.DJI:
                    continue
                gid, slot = dji_resolve_group(rec.config)
                slots = groups.setdefault(gid, [0, 0, 0, 0])
                if rec.state.enabled and rec.streaming:
                    max_vel = rec.config.limits.safe_vel_rad_s * self._safety_scale
                    max_cur = rec.config.limits.safe_torque_nm * self._safety_scale
                    cur = compute_soft_closed_loop_current(rec.config, rec.state, rec.command, max_vel, max_cur)
                    slots[slot] = dji_current_to_raw(rec.config, cur)
                else:
                    slots[slot] = 0
        for gid, slots in groups.items():
            payload = struct.pack(">hhhh", *slots)
            self.send_raw(CANFrame(can_id=gid, data=payload, direction="TX"))

    def _flush_bm_groups(self) -> None:
        groups: dict[int, list[int]] = {}
        with self._lock:
            for rec in self._motors.values():
                if rec.config.brand != MotorBrand.BM:
                    continue
                gid = 0x32 if rec.config.tx_id <= 4 else 0x33
                slot = (rec.config.tx_id - 1) % 4
                slots = groups.setdefault(gid, [0, 0, 0, 0])
                if rec.state.enabled and rec.streaming:
                    val = int(clamp(rec.command.target_vel_rad_s * 100.0, -30000.0, 30000.0))
                    slots[slot] = -val if rec.config.reverse else val
                else:
                    slots[slot] = 0
        for gid, slots in groups.items():
            payload = struct.pack(">hhhh", *slots)
            self.send_raw(CANFrame(can_id=gid, data=payload, direction="TX"))

    def _tx_loop(self) -> None:
        while not self._stop_event.is_set():
            now = time.time()
            has_dji = False
            has_bm = False
            with self._lock:
                period = 1.0 / self._tx_rate_hz
                recs = list(self._motors.values())
                for rec in recs:
                    if rec.state.online and (now - rec.state.last_rx_time) > 1.2:
                        rec.state.online = False
                        rec.state.state_text = "离线"
                    if rec.config.brand == MotorBrand.DJI:
                        has_dji = True
                    elif rec.config.brand == MotorBrand.BM:
                        has_bm = True

            for rec in recs:
                if not rec.streaming:
                    continue
                if rec.config.brand in (MotorBrand.DJI, MotorBrand.BM):
                    continue
                self._send_single_motor_ctrl(rec)

            if has_dji:
                self._flush_dji_groups()
            if has_bm:
                self._flush_bm_groups()

            time.sleep(period)
