//! Just A Frame · RM Motor Studio Rust + Tauri v2 库入口。

pub mod commands;
pub mod core;

use commands::AppState;
use tauri::{Manager, WindowEvent};

pub fn run() {
    tauri::Builder::default()
        .manage(AppState::new())
        .on_window_event(|window, event| {
            if matches!(event, WindowEvent::Destroyed) {
                if let Some(st) = window.try_state::<AppState>() {
                    st.manager.disconnect();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_bootstrap,
            commands::list_ports,
            commands::connect_device,
            commands::disconnect_device,
            commands::get_snapshot,
            commands::set_safety_scale,
            commands::set_tx_rate_hz,
            commands::scan_bus,
            commands::add_motor_from_preset,
            commands::remove_motor,
            commands::enable_motor,
            commands::disable_motor,
            commands::clear_error,
            commands::zero_motor,
            commands::soft_zero_all,
            commands::enable_all,
            commands::emergency_stop_all,
            commands::set_command,
            commands::stop_streaming,
            commands::clear_history,
            commands::read_all_params,
            commands::write_params_batch,
            commands::save_params_to_flash,
            commands::clear_frame_log,
            commands::send_raw_can,
        ])
        .run(tauri::generate_context!())
        .expect("启动 RM Motor Studio Tauri 应用失败");
}
