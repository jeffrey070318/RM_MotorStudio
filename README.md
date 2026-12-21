# Just A Frame · RM Motor Studio

面向 RoboMaster 战队与机器人开发者的通用 USB-CAN 多电机调试上位机（Python / PySide6）。

## 核心功能

- **多后端 USB-CAN 接入**：达妙 USB2CAN（串口 921600）、通用 SLCAN / CANable、GS_USB / CandleLight、内置免硬件仿真总线；支持 `1 Mbps / 500 kbps / 250 kbps / 125 kbps` 波特率。
- **单机调试与示波器**：位置 / 速度 / 力矩电流 / MIT·PVT 模式切换、点动、安全标零向导、`°/RPM` 与 `rad/rad·s⁻¹` 实时单位切换、可缩放实时波形。
- **多机总控与总线探测**：一键扫描在线电机、右侧卡片列表管理、批量使能/失能。
- **参数配置与 CAN 分析**：支持达妙 / 灵足参数表读写及 CAN 报文实时抓包过滤。
- **安全保护**：顶栏全局安全出力比例限制、全局急停快捷键 `Space`。

## 支持电机预设

| 品牌 | 预设型号 | 协议 / 说明 |
| :--- | :--- | :--- |
| 达妙 DM | `DM-J4310 (24V/48V)`、`DM-J4340 (24V/48V)`、`DM-J6006`、`DM-J8006`、`DM-J8009/P`、`DM-J10010L`、`DM-J10010`、`DM-H3510`、`DM-H6215`、`DM-G6220`、`DM-J6248P` | MIT / 位置速度 / 速度 / PVT |
| 大疆 DJI | `M3508 + C620`、`M2006 + C610`、`GM6020`（电流 / 电压） | 标准反馈帧 + 上位机软闭环 |
| 灵足时代 RobStride | `RS01 / RS02`、`RS03`、`RS04`、`RS01 (MIT)` | 29 位私有扩展帧 / MIT 标准帧 |
| 小米 CyberGear | `CyberGear` | 29 位扩展帧 |
| 瓴控 LK | `MF9025 / MG` | `0x140 + ID` 转矩与软闭环 |
| 本末科技 BM | `M1502D` | 反馈 `0x96 + ID`，控制 `0x32 / 0x33` |
| 海泰机电 HT04 | `HT04` | 标准 MIT 协议 |

## 快速开始

### 方式一：直接运行发行包（Windows x64）

- **Rust + Tauri v2 单文件版（推荐，约 3.5 MB）**：从 GitHub Releases 下载 `RM_MotorStudio-v*-rust-win64.exe`，双击直接运行，无需解压与 Python 环境（依赖 Windows 11 自带 WebView2）。
- **Python + PySide6 便携版**：从 GitHub Releases 下载 `RM_MotorStudio-v*-win64.zip`，解压后双击运行 `RM_MotorStudio.exe`。

源码与构建说明见根目录（Python 版）与 [rust/README.md](rust/README.md)（Rust + Tauri v2 版）。

### 方式二：源码运行（Python >= 3.11 + uv）

```bash
uv sync
uv run python app.py
```

Windows 下也可在完成 `uv sync` 后直接双击 `start.bat` 启动。

## 测试与打包

运行单元测试：

```bash
uv run pytest
```

使用 PyInstaller 构建 Windows 便携版：

```bash
uv run --with pyinstaller pyinstaller --noconfirm RM_MotorStudio.spec
```

输出位于 `dist/RM_MotorStudio/`。
