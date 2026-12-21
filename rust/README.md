# RM Motor Studio · Rust + Tauri v2 版本

与根目录 Python (PySide6) 基线保持功能全同步的 Rust 后端 + TypeScript/Canvas 前端实现。

## 环境前提

- Rust 工具链（`rustc` / `cargo`，Windows 下使用 `x86_64-pc-windows-msvc`，建议将 `RUSTUP_HOME`、`CARGO_HOME` 放在 D 盘）
- Node.js >= 20
- Windows 11 自带 WebView2 运行时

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
