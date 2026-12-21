"""USB 转 CAN 传输后端：达妙 USB2CAN、SLCAN/CANable、python-can(GS_USB) 与内置仿真总线。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
import math
import struct
import threading
import time

import serial
from serial.tools import list_ports

from core.can_types import (
    AdapterKind,
    CANFrame,
    DM_USB2CAN_BAUD_INDEX,
    SLCAN_BAUD_CMD,
)

FrameCallback = Callable[[CANFrame], None]


@dataclass(slots=True)
class SerialPortInfo:
    """本机串口设备描述。"""

    device: str
    description: str
    hwid: str
    likely_can: bool = False


def list_serial_ports() -> list[SerialPortInfo]:
    """枚举本机 COM 口并标记疑似 USB 转 CAN / 串口调试器设备。"""
    keywords = ("usb", "ch340", "cp210", "stm", "can", "cdc", "ftdi", "serial", "gd32", "damiao")
    ports: list[SerialPortInfo] = []
    for p in list_ports.comports():
        desc = f"{p.description or ''} {p.manufacturer or ''} {p.hwid or ''}".lower()
        is_bt = "bluetooth" in desc or "bthenum" in desc or "蓝牙" in desc
        likely = (not is_bt) and any(k in desc for k in keywords)
        ports.append(
            SerialPortInfo(
                device=p.device,
                description=p.description or p.device,
                hwid=p.hwid or "",
                likely_can=likely,
            )
        )
    ports.sort(key=lambda x: (not x.likely_can, x.device))
    return ports


# ---------------------------------------------------------------------------
# 达妙 USB2CAN 开放串口协议编解码（严格对齐 USB 转CAN 帧格式.xlsx）
# ---------------------------------------------------------------------------

def encode_dm_usb2can_tx(frame: CANFrame, ack: bool = False) -> bytes:
    """打包达妙 USB2CAN 30 字节发送帧（帧头 55 AA 1E）。"""
    payload = frame.data[:8].ljust(8, b"\x00")
    cmd = 0x01 if ack else 0x03
    ide = 1 if frame.is_ext else 0
    rtr = 1 if frame.is_rtr else 0
    return struct.pack(
        "<BBBBIIBIBBBB8sB",
        0x55,
        0xAA,
        0x1E,
        cmd,
        1,  # 发送次数 = 1
        0,  # 时间间隔 = 0
        ide,
        frame.can_id & (0x1FFFFFFF if frame.is_ext else 0x7FF),
        rtr,
        len(frame.data[:8]),
        0,  # idAcc
        0,  # dataAcc
        payload,
        0x00,  # CRC 底层未解析
    )


def encode_dm_usb2can_baud(baudrate: int) -> bytes:
    """打包达妙 USB2CAN CAN 波特率设置命令（55 05 IDX AA 55）。"""
    idx = DM_USB2CAN_BAUD_INDEX.get(baudrate, 0)
    return bytes((0x55, 0x05, idx, 0xAA, 0x55))


def parse_dm_usb2can_stream(buf: bytearray) -> list[CANFrame]:
    """从流式串口缓冲中提取全部完整的 16 字节达妙 USB2CAN 接收帧。"""
    frames: list[CANFrame] = []
    while len(buf) >= 16:
        head = buf.find(b"\xAA")
        if head < 0:
            buf.clear()
            break
        if head > 0:
            del buf[:head]
        if len(buf) < 16:
            break
        if buf[15] != 0x55:
            del buf[0]
            continue

        raw = bytes(buf[:16])
        del buf[:16]
        cmd = raw[1]
        if cmd != 0x11:  # 仅 0x11 为有效 CAN 接收帧；0x00 心跳/0x12 发送回执/0x13 波特率回执忽略
            continue
        fmt = raw[2]
        dlc = min(fmt & 0x3F, 8)
        is_ext = bool((fmt >> 6) & 0x01)
        is_rtr = bool((fmt >> 7) & 0x01)
        can_id = struct.unpack_from("<I", raw, 3)[0]
        data = raw[7 : 7 + dlc]
        frames.append(CANFrame(can_id=can_id, data=data, is_ext=is_ext, is_rtr=is_rtr, direction="RX"))
    return frames


# ---------------------------------------------------------------------------
# SLCAN / CANable (Lawicel ASCII) 编解码
# ---------------------------------------------------------------------------

def encode_slcan_tx(frame: CANFrame) -> bytes:
    """将 CANFrame 编码为 Lawicel SLCAN ASCII 命令。"""
    payload = frame.data[:8]
    dlc = len(payload)
    hex_data = payload.hex().upper()
    if frame.is_ext:
        prefix = "R" if frame.is_rtr else "T"
        return f"{prefix}{frame.can_id & 0x1FFFFFFF:08X}{dlc}{'' if frame.is_rtr else hex_data}\r".encode("ascii")
    prefix = "r" if frame.is_rtr else "t"
    return f"{prefix}{frame.can_id & 0x7FF:03X}{dlc}{'' if frame.is_rtr else hex_data}\r".encode("ascii")


def parse_slcan_line(line: bytes) -> CANFrame | None:
    """解析单条 SLCAN 回传帧（以 CR 分隔，不含 CR）。"""
    if len(line) < 5:
        return None
    text = line.decode("ascii", errors="ignore").strip()
    if not text:
        return None
    tag = text[0]
    if tag not in ("t", "T", "r", "R"):
        return None
    is_ext = tag in ("T", "R")
    is_rtr = tag in ("r", "R")
    id_len = 8 if is_ext else 3
    if len(text) < 1 + id_len + 1:
        return None
    try:
        can_id = int(text[1 : 1 + id_len], 16)
        dlc = int(text[1 + id_len], 16)
    except ValueError:
        return None
    if dlc > 8:
        return None
    data_hex = text[2 + id_len : 2 + id_len + dlc * 2]
    if is_rtr:
        data = b""
    else:
        if len(data_hex) < dlc * 2:
            return None
        try:
            data = bytes.fromhex(data_hex)
        except ValueError:
            return None
    return CANFrame(can_id=can_id, data=data, is_ext=is_ext, is_rtr=is_rtr, direction="RX")


# ---------------------------------------------------------------------------
# 传输基类与各具体后端
# ---------------------------------------------------------------------------

class BaseCanTransport(ABC):
    """USB 转 CAN 适配器统一接口。"""

    def __init__(self) -> None:
        self._rx_callback: FrameCallback | None = None
        self._connected = False

    def set_rx_callback(self, callback: FrameCallback | None) -> None:
        self._rx_callback = callback

    @property
    def connected(self) -> bool:
        return self._connected

    def _emit_rx(self, frame: CANFrame) -> None:
        cb = self._rx_callback
        if cb is not None:
            cb(frame)

    @abstractmethod
    def open(self, port: str, can_baudrate: int = 1000000, serial_baudrate: int = 921600) -> None:
        """打开设备连接并启动接收线程。"""

    @abstractmethod
    def close(self) -> None:
        """关闭连接并释放硬件资源。"""

    @abstractmethod
    def send(self, frame: CANFrame) -> bool:
        """发送一帧 CAN 报文。"""


class DamiaoUsb2CanTransport(BaseCanTransport):
    """达妙 USB2CAN（开放串口协议，默认串口 921600bps）。"""

    def __init__(self) -> None:
        super().__init__()
        self._ser: serial.Serial | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._tx_lock = threading.Lock()

    def open(self, port: str, can_baudrate: int = 1000000, serial_baudrate: int = 921600) -> None:
        self.close()
        self._ser = serial.Serial(port=port, baudrate=serial_baudrate, timeout=0.02, write_timeout=0.05)
        self._ser.reset_input_buffer()
        self._ser.reset_output_buffer()
        # 配置 CAN 波特率并发送一次心跳握手
        self._ser.write(encode_dm_usb2can_baud(can_baudrate))
        time.sleep(0.02)
        self._ser.write(bytes((0x55, 0x04, 0xAA, 0x55)))
        self._stop.clear()
        self._connected = True
        self._thread = threading.Thread(target=self._rx_loop, name="dm-usb2can-rx", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._connected = False
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        self._thread = None
        if self._ser is not None:
            if self._ser.is_open:
                self._ser.close()
            self._ser = None

    def send(self, frame: CANFrame) -> bool:
        ser = self._ser
        if not self._connected or ser is None or not ser.is_open:
            return False
        raw = encode_dm_usb2can_tx(frame, ack=False)
        with self._tx_lock:
            try:
                ser.write(raw)
                return True
            except serial.SerialException:
                return False

    def _rx_loop(self) -> None:
        buf = bytearray()
        while not self._stop.is_set() and self._ser is not None:
            try:
                waiting = self._ser.in_waiting
                chunk = self._ser.read(waiting if waiting > 0 else 16)
            except serial.SerialException:
                self._connected = False
                break
            if not chunk:
                continue
            buf.extend(chunk)
            for frame in parse_dm_usb2can_stream(buf):
                self._emit_rx(frame)


class SlcanTransport(BaseCanTransport):
    """通用 SLCAN / CANable / Lawicel 串口转 CAN 后端。"""

    def __init__(self) -> None:
        super().__init__()
        self._ser: serial.Serial | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._tx_lock = threading.Lock()

    def open(self, port: str, can_baudrate: int = 1000000, serial_baudrate: int = 115200) -> None:
        self.close()
        self._ser = serial.Serial(port=port, baudrate=serial_baudrate, timeout=0.02, write_timeout=0.05)
        self._ser.reset_input_buffer()
        self._ser.write(b"C\r")
        time.sleep(0.02)
        self._ser.write(SLCAN_BAUD_CMD.get(can_baudrate, b"S8\r"))
        time.sleep(0.02)
        self._ser.write(b"O\r")
        self._stop.clear()
        self._connected = True
        self._thread = threading.Thread(target=self._rx_loop, name="slcan-rx", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._connected = False
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        self._thread = None
        if self._ser is not None:
            if self._ser.is_open:
                try:
                    self._ser.write(b"C\r")
                except serial.SerialException:
                    pass
                self._ser.close()
            self._ser = None

    def send(self, frame: CANFrame) -> bool:
        ser = self._ser
        if not self._connected or ser is None or not ser.is_open:
            return False
        raw = encode_slcan_tx(frame)
        with self._tx_lock:
            try:
                ser.write(raw)
                return True
            except serial.SerialException:
                return False

    def _rx_loop(self) -> None:
        buf = bytearray()
        while not self._stop.is_set() and self._ser is not None:
            try:
                waiting = self._ser.in_waiting
                chunk = self._ser.read(waiting if waiting > 0 else 32)
            except serial.SerialException:
                self._connected = False
                break
            if not chunk:
                continue
            buf.extend(chunk)
            while True:
                idx = buf.find(b"\r")
                if idx < 0:
                    break
                line = bytes(buf[:idx])
                del buf[: idx + 1]
                frame = parse_slcan_line(line)
                if frame is not None:
                    self._emit_rx(frame)


class PythonCanTransport(BaseCanTransport):
    """基于 python-can 的原生 USB CAN 后端（适配 GS_USB / CandleLight 等）。"""

    def __init__(self, interface: str = "gs_usb") -> None:
        super().__init__()
        self._interface = interface
        self._bus = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def open(self, port: str, can_baudrate: int = 1000000, serial_baudrate: int = 921600) -> None:
        import can

        self.close()
        channel: str | int = 0 if (not port or port == "0") else port
        self._bus = can.Bus(interface=self._interface, channel=channel, bitrate=can_baudrate)
        self._stop.clear()
        self._connected = True
        self._thread = threading.Thread(target=self._rx_loop, name="pycan-rx", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._connected = False
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        self._thread = None
        if self._bus is not None:
            self._bus.shutdown()
            self._bus = None

    def send(self, frame: CANFrame) -> bool:
        import can

        if not self._connected or self._bus is None:
            return False
        msg = can.Message(
            arbitration_id=frame.can_id,
            data=frame.data[:8],
            is_extended_id=frame.is_ext,
            is_remote_frame=frame.is_rtr,
        )
        try:
            self._bus.send(msg)
            return True
        except can.CanError:
            return False

    def _rx_loop(self) -> None:
        while not self._stop.is_set() and self._bus is not None:
            msg = self._bus.recv(timeout=0.05)
            if msg is None:
                continue
            self._emit_rx(
                CANFrame(
                    can_id=msg.arbitration_id,
                    data=bytes(msg.data),
                    is_ext=msg.is_extended_id,
                    is_rtr=msg.is_remote_frame,
                    direction="RX",
                )
            )


# ---------------------------------------------------------------------------
# 内置教学仿真总线（无硬件直接演示达妙/大疆/灵足完整收发与物理响应）
# ---------------------------------------------------------------------------

def _float_to_uint(val: float, vmin: float, vmax: float, bits: int) -> int:
    clamped = max(vmin, min(vmax, val))
    span = vmax - vmin
    return int(round((clamped - vmin) * ((1 << bits) - 1) / span))


def _uint_to_float(raw: int, vmin: float, vmax: float, bits: int) -> float:
    return vmin + (raw & ((1 << bits) - 1)) * (vmax - vmin) / ((1 << bits) - 1)


@dataclass
class _SimDmNode:
    tx_id: int
    rx_id: int
    p_max: float
    v_max: float
    t_max: float
    pos: float = 0.0
    vel: float = 0.0
    torque: float = 0.0
    enabled: bool = False
    ctrl_mode: int = 1  # 1=MIT, 2=POS_VEL, 3=VEL, 4=PVT
    target_pos: float = 0.0
    target_vel: float = 0.0
    target_kp: float = 0.0
    target_kd: float = 0.0
    target_tau: float = 0.0
    mos_temp: float = 31.0
    rotor_temp: float = 33.0
    regs: dict[int, tuple[str, float | int]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.regs = {
            0x00: ("f", 18.0),      # UV_Value
            0x02: ("f", 100.0),     # OT_Value
            0x03: ("f", 0.8),       # OC_Value
            0x07: ("u", self.rx_id),
            0x08: ("u", self.tx_id),
            0x09: ("u", 50000),     # TIMEOUT
            0x0A: ("u", self.ctrl_mode),
            0x15: ("f", self.p_max),
            0x16: ("f", self.v_max),
            0x17: ("f", self.t_max),
            0x19: ("f", 0.05),      # KP_ASR
            0x1A: ("f", 0.005),     # KI_ASR
            0x1B: ("f", 30.0),      # KP_APR
            0x1C: ("f", 0.0),       # KI_APR
            0x23: ("u", 4),         # CAN 波特率 1M
            0x3C: ("f", 24.2),      # VBus
        }


@dataclass
class _SimDjiNode:
    motor_id: int  # 1..8
    rx_id: int
    pos_rad: float = 0.4
    vel_rad_s: float = 0.0
    cmd_raw: int = 0
    temp_c: int = 29


@dataclass
class _SimRsNode:
    motor_id: int
    master_id: int = 0xFD
    p_max: float = 12.5
    v_max: float = 44.0
    t_max: float = 17.0
    pos: float = -0.3
    vel: float = 0.0
    torque: float = 0.0
    enabled: bool = False
    run_mode: int = 0
    target_pos: float = 0.0
    target_vel: float = 0.0
    target_kp: float = 0.0
    target_kd: float = 0.0
    target_tau: float = 0.0
    temp_c: float = 30.5
    vbus: float = 24.1


class SimCanTransport(BaseCanTransport):
    """内置虚拟 USB-CAN 仿真总线：模拟 DM4310(ID1)、DM8009(ID2)、M3508(ID1)、灵足 RS01(ID127)。"""

    def __init__(self) -> None:
        super().__init__()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._dm_nodes: dict[int, _SimDmNode] = {}
        self._dji_nodes: dict[int, _SimDjiNode] = {}
        self._rs_nodes: dict[int, _SimRsNode] = {}
        self._reset_nodes()

    def _reset_nodes(self) -> None:
        self._dm_nodes = {
            0x01: _SimDmNode(tx_id=0x01, rx_id=0x11, p_max=12.5, v_max=30.0, t_max=10.0, pos=0.35),
            0x02: _SimDmNode(tx_id=0x02, rx_id=0x12, p_max=6.283, v_max=45.0, t_max=54.0, pos=-0.52),
        }
        self._dji_nodes = {
            1: _SimDjiNode(motor_id=1, rx_id=0x201, pos_rad=0.6),
        }
        self._rs_nodes = {
            0x7F: _SimRsNode(motor_id=0x7F, master_id=0xFD, pos=-0.25),
        }

    def open(self, port: str = "SIM", can_baudrate: int = 1000000, serial_baudrate: int = 921600) -> None:
        self.close()
        self._reset_nodes()
        self._stop.clear()
        self._connected = True
        self._thread = threading.Thread(target=self._sim_loop, name="sim-can-bus", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._connected = False
        self._stop.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.3)
        self._thread = None

    def send(self, frame: CANFrame) -> bool:
        if not self._connected:
            return False
        replies: list[CANFrame] = []
        with self._lock:
            if frame.is_ext:
                replies.extend(self._handle_rs_frame(frame))
            elif frame.can_id == 0x7FF and len(frame.data) >= 4:
                replies.extend(self._handle_dm_param_frame(frame))
            elif frame.can_id in (0x200, 0x1FF, 0x2FF, 0x1FE, 0x2FE) and len(frame.data) == 8:
                self._handle_dji_group_frame(frame)
            else:
                replies.extend(self._handle_dm_ctrl_frame(frame))
        for rep in replies:
            self._emit_rx(rep)
        return True

    def _pack_dm_feedback(self, node: _SimDmNode) -> CANFrame:
        state_nibble = 1 if node.enabled else 0
        b0 = ((state_nibble & 0x0F) << 4) | (node.tx_id & 0x0F)
        p_u = _float_to_uint(node.pos, -node.p_max, node.p_max, 16)
        v_u = _float_to_uint(node.vel, -node.v_max, node.v_max, 12)
        t_u = _float_to_uint(node.torque, -node.t_max, node.t_max, 12)
        data = bytes((
            b0,
            (p_u >> 8) & 0xFF,
            p_u & 0xFF,
            (v_u >> 4) & 0xFF,
            ((v_u & 0x0F) << 4) | ((t_u >> 8) & 0x0F),
            t_u & 0xFF,
            int(node.mos_temp) & 0xFF,
            int(node.rotor_temp) & 0xFF,
        ))
        return CANFrame(can_id=node.rx_id, data=data, is_ext=False, direction="RX")

    def _handle_dm_param_frame(self, frame: CANFrame) -> list[CANFrame]:
        tx_id = frame.data[0] | (frame.data[1] << 8)
        op = frame.data[2]
        rid = frame.data[3]
        node = self._dm_nodes.get(tx_id)
        if node is None:
            return []
        if op == 0x33:  # 读参数
            entry = node.regs.get(rid, ("f", 0.0))
            raw_val = struct.pack("<f", float(entry[1])) if entry[0] == "f" else struct.pack("<I", int(entry[1]))
            resp = bytes((tx_id & 0xFF, (tx_id >> 8) & 0xFF, 0x33, rid)) + raw_val
            return [CANFrame(can_id=node.rx_id, data=resp, direction="RX")]
        if op == 0x55 and len(frame.data) == 8:  # 写参数
            old_type = node.regs.get(rid, ("f", 0.0))[0]
            val: float | int = struct.unpack_from("<f", frame.data, 4)[0] if old_type == "f" else struct.unpack_from("<I", frame.data, 4)[0]
            node.regs[rid] = (old_type, val)
            if rid == 0x0A:
                node.ctrl_mode = int(val)
            elif rid == 0x15:
                node.p_max = float(val)
            elif rid == 0x16:
                node.v_max = float(val)
            elif rid == 0x17:
                node.t_max = float(val)
            return [CANFrame(can_id=node.rx_id, data=bytes(frame.data), direction="RX")]
        if op == 0xAA and rid == 0x01:  # 存入 Flash
            resp = bytes((tx_id & 0xFF, (tx_id >> 8) & 0xFF, 0xAA, 0x01, 0, 0, 0, 0))
            return [CANFrame(can_id=node.rx_id, data=resp, direction="RX")]
        return []

    def _handle_dm_ctrl_frame(self, frame: CANFrame) -> list[CANFrame]:
        base_id = frame.can_id & 0xFF
        mode_offset = frame.can_id & 0xF00
        node = self._dm_nodes.get(base_id)
        if node is None:
            return []
        d = frame.data
        if len(d) == 8 and d[:7] == b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF":
            tail = d[7]
            if tail == 0xFC:
                node.enabled = True
            elif tail == 0xFD:
                node.enabled = False
                node.torque = 0.0
            elif tail == 0xFE:
                node.pos = 0.0
                node.target_pos = 0.0
            elif tail == 0xFB:
                pass
            return [self._pack_dm_feedback(node)]

        if mode_offset == 0x000 and len(d) == 8:
            p_u = (d[0] << 8) | d[1]
            v_u = (d[2] << 4) | (d[3] >> 4)
            kp_u = ((d[3] & 0x0F) << 8) | d[4]
            kd_u = (d[5] << 4) | (d[6] >> 4)
            t_u = ((d[6] & 0x0F) << 8) | d[7]
            node.ctrl_mode = 1
            node.target_pos = _uint_to_float(p_u, -node.p_max, node.p_max, 16)
            node.target_vel = _uint_to_float(v_u, -node.v_max, node.v_max, 12)
            node.target_kp = _uint_to_float(kp_u, 0.0, 500.0, 12)
            node.target_kd = _uint_to_float(kd_u, 0.0, 5.0, 12)
            node.target_tau = _uint_to_float(t_u, -node.t_max, node.t_max, 12)
            return [self._pack_dm_feedback(node)]
        if mode_offset == 0x100 and len(d) == 8:
            node.ctrl_mode = 2
            node.target_pos, node.target_vel = struct.unpack("<ff", d)
            return [self._pack_dm_feedback(node)]
        if mode_offset == 0x200 and len(d) >= 4:
            node.ctrl_mode = 3
            node.target_vel = struct.unpack_from("<f", d, 0)[0]
            return [self._pack_dm_feedback(node)]
        if mode_offset == 0x300 and len(d) == 8:
            node.ctrl_mode = 4
            p_des = struct.unpack_from("<f", d, 0)[0]
            v_lim = struct.unpack_from("<H", d, 4)[0] / 100.0
            node.target_pos = p_des
            node.target_vel = v_lim
            return [self._pack_dm_feedback(node)]
        return []

    def _handle_dji_group_frame(self, frame: CANFrame) -> None:
        cmds = struct.unpack(">hhhh", frame.data)
        if frame.can_id == 0x200:
            for slot in range(4):
                node = self._dji_nodes.get(slot + 1)
                if node is not None:
                    node.cmd_raw = cmds[slot]

    def _pack_rs_feedback(self, node: _SimRsNode) -> CANFrame:
        pattern = 2 if node.enabled else 0
        ext_id = (0x02 << 24) | (pattern << 22) | (node.motor_id << 8) | node.master_id
        p_u = _float_to_uint(node.pos, -node.p_max, node.p_max, 16)
        v_u = _float_to_uint(node.vel, -node.v_max, node.v_max, 16)
        t_u = _float_to_uint(node.torque, -node.t_max, node.t_max, 16)
        tp_u = int(node.temp_c * 10.0)
        data = struct.pack(">HHHH", p_u, v_u, t_u, tp_u)
        return CANFrame(can_id=ext_id, data=data, is_ext=True, direction="RX")

    def _handle_rs_frame(self, frame: CANFrame) -> list[CANFrame]:
        comm_type = (frame.can_id >> 24) & 0x1F
        target_id = frame.can_id & 0xFF
        node = self._rs_nodes.get(target_id)
        if node is None:
            return []
        if comm_type == 0x00:  # GET_ID
            ext_id = (0x00 << 24) | (node.motor_id << 8) | 0xFE
            return [CANFrame(can_id=ext_id, data=b"\x01\x02\x03\x04\x05\x06\x07\x08", is_ext=True, direction="RX")]
        if comm_type == 0x03:  # ENABLE
            node.enabled = True
            return [self._pack_rs_feedback(node)]
        if comm_type == 0x04:  # STOP
            node.enabled = False
            node.torque = 0.0
            return [self._pack_rs_feedback(node)]
        if comm_type == 0x06:  # SET_ZERO
            node.pos = 0.0
            node.target_pos = 0.0
            return [self._pack_rs_feedback(node)]
        if comm_type == 0x01 and len(frame.data) == 8:  # MOTION_CTRL
            t_u = (frame.can_id >> 8) & 0xFFFF
            p_u, v_u, kp_u, kd_u = struct.unpack(">HHHH", frame.data)
            node.run_mode = 0
            node.target_tau = _uint_to_float(t_u, -node.t_max, node.t_max, 16)
            node.target_pos = _uint_to_float(p_u, -node.p_max, node.p_max, 16)
            node.target_vel = _uint_to_float(v_u, -node.v_max, node.v_max, 16)
            node.target_kp = _uint_to_float(kp_u, 0.0, 500.0, 16)
            node.target_kd = _uint_to_float(kd_u, 0.0, 5.0, 16)
            return [self._pack_rs_feedback(node)]
        if comm_type == 0x11 and len(frame.data) >= 2:  # GET_PARAM
            idx = struct.unpack_from("<H", frame.data, 0)[0]
            val_bytes = struct.pack("<f", node.vbus if idx == 0x701C else node.pos)
            if idx == 0x7005:
                val_bytes = bytes((node.run_mode, 0, 0, 0))
            ext_id = (0x11 << 24) | (node.motor_id << 8) | node.master_id
            return [CANFrame(can_id=ext_id, data=struct.pack("<HBB", idx, 0, 0) + val_bytes, is_ext=True, direction="RX")]
        if comm_type == 0x12 and len(frame.data) == 8:  # SET_PARAM
            idx = struct.unpack_from("<H", frame.data, 0)[0]
            if idx == 0x7005:
                node.run_mode = frame.data[4]
            elif idx == 0x7016:
                node.target_pos = struct.unpack_from("<f", frame.data, 4)[0]
            elif idx == 0x700A:
                node.target_vel = struct.unpack_from("<f", frame.data, 4)[0]
            elif idx == 0x7006:
                node.target_tau = struct.unpack_from("<f", frame.data, 4)[0] * 0.8
            return [self._pack_rs_feedback(node)]
        return []

    def _sim_loop(self) -> None:
        dt = 0.02  # 50Hz 物理积分与主动遥测回传
        while not self._stop.is_set():
            emitted: list[CANFrame] = []
            with self._lock:
                # 达妙电机一阶刚体动力学步进
                for node in self._dm_nodes.values():
                    if node.enabled:
                        if node.ctrl_mode == 1:
                            tau = (
                                node.target_kp * (node.target_pos - node.pos)
                                + node.target_kd * (node.target_vel - node.vel)
                                + node.target_tau
                            )
                        elif node.ctrl_mode in (2, 4):
                            err = node.target_pos - node.pos
                            v_lim = max(0.5, abs(node.target_vel))
                            v_ref = max(-v_lim, min(v_lim, err * 6.0))
                            tau = (v_ref - node.vel) * 2.5
                        else:
                            tau = (node.target_vel - node.vel) * 2.0
                        tau = max(-node.t_max, min(node.t_max, tau))
                        node.torque = tau
                        acc = (tau - 0.15 * node.vel) / 0.03
                        node.vel = max(-node.v_max, min(node.v_max, node.vel + acc * dt))
                        node.pos = max(-node.p_max, min(node.p_max, node.pos + node.vel * dt))
                    else:
                        node.torque = 0.0
                        node.vel *= 0.88
                        node.pos += node.vel * dt
                    node.mos_temp = 31.0 + abs(node.torque) * 0.6
                    node.rotor_temp = 33.0 + abs(node.torque) * 0.9

                # 大疆 M3508 持续广播 0x201 反馈（模拟实机上电自动发反馈）
                for dji in self._dji_nodes.values():
                    cur_a = (dji.cmd_raw / 16384.0) * 20.0
                    acc = (cur_a * 0.6 - 0.08 * dji.vel_rad_s) / 0.02
                    dji.vel_rad_s += acc * dt
                    dji.pos_rad += dji.vel_rad_s * dt
                    ecd = int((dji.pos_rad % (2.0 * math.pi)) / (2.0 * math.pi) * 8192.0) % 8192
                    rpm = int(max(-32000, min(32000, dji.vel_rad_s * 60.0 / (2.0 * math.pi))))
                    raw_curr = int(max(-16384, min(16384, dji.cmd_raw)))
                    payload = struct.pack(">HhhBB", ecd, rpm, raw_curr, dji.temp_c, 0)
                    emitted.append(CANFrame(can_id=dji.rx_id, data=payload, direction="RX"))

                # 灵足 RS01 动力学步进
                for rs in self._rs_nodes.values():
                    if rs.enabled:
                        if rs.run_mode == 0:
                            tau = (
                                rs.target_kp * (rs.target_pos - rs.pos)
                                + rs.target_kd * (rs.target_vel - rs.vel)
                                + rs.target_tau
                            )
                        elif rs.run_mode in (1, 5):
                            tau = (rs.target_pos - rs.pos) * 18.0 - rs.vel * 1.5
                        elif rs.run_mode == 2:
                            tau = (rs.target_vel - rs.vel) * 2.5
                        else:
                            tau = rs.target_tau
                        tau = max(-rs.t_max, min(rs.t_max, tau))
                        rs.torque = tau
                        rs.vel = max(-rs.v_max, min(rs.v_max, rs.vel + (tau - 0.12 * rs.vel) / 0.03 * dt))
                        rs.pos = max(-rs.p_max, min(rs.p_max, rs.pos + rs.vel * dt))
                    else:
                        rs.torque = 0.0
                        rs.vel *= 0.88
                        rs.pos += rs.vel * dt

            for f in emitted:
                self._emit_rx(f)
            time.sleep(dt)


def create_transport(kind: AdapterKind) -> BaseCanTransport:
    """根据适配器类型创建对应传输实例。"""
    if kind == AdapterKind.SIMULATOR:
        return SimCanTransport()
    if kind == AdapterKind.DAMIAO_USB2CAN:
        return DamiaoUsb2CanTransport()
    if kind == AdapterKind.SLCAN:
        return SlcanTransport()
    return PythonCanTransport(interface="gs_usb")
