"""达妙 USB2CAN 与 SLCAN 传输编解码单元测试。"""

import struct

from core.can_types import CANFrame
from core.transport import (
    encode_dm_usb2can_baud,
    encode_dm_usb2can_tx,
    encode_slcan_tx,
    parse_dm_usb2can_stream,
    parse_slcan_line,
)


def test_dm_usb2can_tx_standard_and_ext() -> None:
    std_frame = CANFrame(can_id=0x01, data=bytes.fromhex("FF FF FF FF FF FF FF FC"), is_ext=False)
    raw = encode_dm_usb2can_tx(std_frame, ack=True)
    assert len(raw) == 30
    assert raw[0:4] == bytes((0x55, 0xAA, 0x1E, 0x01))
    assert raw[12] == 0x00  # 标准帧
    assert struct.unpack_from("<I", raw, 13)[0] == 0x01
    assert raw[18] == 8
    assert raw[21:29] == std_frame.data

    ext_frame = CANFrame(can_id=0x0300FD7F, data=bytes(8), is_ext=True)
    raw_ext = encode_dm_usb2can_tx(ext_frame, ack=False)
    assert raw_ext[3] == 0x03
    assert raw_ext[12] == 0x01  # 扩展帧
    assert struct.unpack_from("<I", raw_ext, 13)[0] == 0x0300FD7F


def test_dm_usb2can_baud_command() -> None:
    assert encode_dm_usb2can_baud(1000000) == bytes((0x55, 0x05, 0x00, 0xAA, 0x55))
    assert encode_dm_usb2can_baud(500000) == bytes((0x55, 0x05, 0x03, 0xAA, 0x55))


def test_dm_usb2can_rx_stream_resync_and_filter() -> None:
    # 混入噪声、心跳帧(CMD=0x00)、有效标准帧(CMD=0x11) 和有效扩展帧(CMD=0x11)
    heartbeat = bytes((0xAA, 0x00, 0x08)) + struct.pack("<I", 0) + bytes(8) + bytes((0x55,))
    std_rx = bytes((0xAA, 0x11, 0x08)) + struct.pack("<I", 0x201) + bytes(range(8)) + bytes((0x55,))
    ext_rx = bytes((0xAA, 0x11, 0x48)) + struct.pack("<I", 0x02007FFD) + bytes(range(10, 18)) + bytes((0x55,))
    buf = bytearray(b"\x12\x34" + heartbeat + std_rx + ext_rx[:5])

    frames = parse_dm_usb2can_stream(buf)
    assert len(frames) == 1
    assert frames[0].can_id == 0x201
    assert not frames[0].is_ext
    assert frames[0].data == bytes(range(8))

    # 补全剩余半帧后应解出扩展帧
    buf.extend(ext_rx[5:])
    frames2 = parse_dm_usb2can_stream(buf)
    assert len(frames2) == 1
    assert frames2[0].is_ext
    assert frames2[0].can_id == 0x02007FFD
    assert frames2[0].data == bytes(range(10, 18))


def test_slcan_roundtrip() -> None:
    f_std = CANFrame(can_id=0x1FF, data=b"\x01\x02\x03\x04")
    enc = encode_slcan_tx(f_std)
    assert enc == b"t1FF401020304\r"
    dec = parse_slcan_line(enc[:-1])
    assert dec is not None
    assert dec.can_id == 0x1FF and not dec.is_ext and dec.data == b"\x01\x02\x03\x04"

    f_ext = CANFrame(can_id=0x0300FD7F, data=b"\xAA\x55", is_ext=True)
    enc_ext = encode_slcan_tx(f_ext)
    assert enc_ext == b"T0300FD7F2AA55\r"
    dec_ext = parse_slcan_line(enc_ext[:-1])
    assert dec_ext is not None
    assert dec_ext.is_ext and dec_ext.can_id == 0x0300FD7F and dec_ext.data == b"\xAA\x55"
