# RM Motor Studio · Rust + Tauri v2 版本

与根目录 Python (PySide6) 基线保持功能全同步的 Rust 后端 + TypeScript/Canvas 前端实现。

## 环境前提

- Rust 工具链（`rustc` / `cargo`，Windows 下支持 `msvc` 或 `gnu`，Linux 下使用默认 `x86_64-unknown-linux-gnu`）
- Node.js >= 20
- 运行时依赖：Windows 10/11 自带 WebView2；Ubuntu/Debian Linux 需安装：
  ```bash
  sudo apt-get install -y libwebkit2gtk-4.1-dev libappindicator3-dev librsvg2-dev libudev-dev libusb-1.0-0-dev pkg-config
  ```

## 本地安装与在线更新（便携版并存）

- 直接运行单文件即为**绿色便携版**；点击左下角「**安装 / 更新**」可将程序一键安装到用户目录（Windows：`%LOCALAPPDATA%\RM_MotorStudio\`；Linux：`~/.local/bin/rm-motor-studio` + `.desktop` 菜单入口），原便携版不受影响。
- 在「**安装 / 更新**」弹窗中可直接检查 GitHub Releases 最新版本并一键下载覆盖重启。

## 开发与构建命令

在 `rust/` 目录执行：

```bash
npm install
npm test
npm run build
```

安装 Rust 工具链后执行后端测试、开发调试与原生发行打包：

```bash
cargo test --manifest-path src-tauri/Cargo.toml
npm run tauri dev
npm run tauri build
```

## 目录结构

| 路径 | 职责 |
| :--- | :--- |
| `src-tauri/src/core/` | CAN 类型、16 款电机预设、全品牌协议编解码、4 类传输后端（含原生 GS_USB 与仿真总线）、多线程调度 |
| `src-tauri/src/commands.rs` | 25 个 Tauri v2 前后端 IPC 命令 |
| `src-tauri/tests/` | 协议、串口/SLCAN/GS_USB 帧编解码与仿真管理器集成测试 |
| `src/` | Obsidian Prism / Soft Slate 双主题界面、字符矩阵波纹背景与可缩放 60fps Canvas 示波器 |
