/** Tauri v2 IPC 强类型调用封装。 */

import { invoke } from "@tauri-apps/api/core";
import type {
  ActionResult,
  AdapterKind,
  BootstrapData,
  ControlCommand,
  InstallStatus,
  MotorConfig,
  ParamWriteEntry,
  SerialPortInfo,
  UiSnapshot,
  UpdateCheckResult,
  WaveGenConfig,
} from "./types";

export const api = {
  getBootstrap: () => invoke<BootstrapData>("get_bootstrap"),
  listPorts: () => invoke<SerialPortInfo[]>("list_ports"),
  connectDevice: (kind: AdapterKind, port: string, canBaudrate: number, serialBaudrate: number) =>
    invoke<string>("connect_device", { kind, port, canBaudrate, serialBaudrate }),
  disconnectDevice: () => invoke<void>("disconnect_device"),
  getSnapshot: (selectedUid: string | null, canFilter: string, includeCanFrames: boolean) =>
    invoke<UiSnapshot>("get_snapshot", { selectedUid, canFilter, includeCanFrames }),
  setSafetyScale: (scale: number) => invoke<void>("set_safety_scale", { scale }),
  setTxRateHz: (hz: number) => invoke<void>("set_tx_rate_hz", { hz }),
  scanBus: () => invoke<MotorConfig[]>("scan_bus"),
  addMotorFromPreset: (
    presetKey: string,
    name: string,
    txId: number,
    rxId: number,
    reverse: boolean,
    safeTorqueNm: number,
  ) =>
    invoke<MotorConfig>("add_motor_from_preset", {
      presetKey,
      name,
      txId,
      rxId,
      reverse,
      safeTorqueNm,
    }),
  removeMotor: (uid: string) => invoke<void>("remove_motor", { uid }),
  enableMotor: (uid: string) => invoke<boolean>("enable_motor", { uid }),
  disableMotor: (uid: string) => invoke<boolean>("disable_motor", { uid }),
  clearError: (uid: string) => invoke<boolean>("clear_error", { uid }),
  zeroMotor: (uid: string, hardwareZero: boolean) =>
    invoke<ActionResult>("zero_motor", { uid, hardwareZero }),
  softZeroAll: () => invoke<number>("soft_zero_all"),
  enableAll: () => invoke<void>("enable_all"),
  emergencyStopAll: () => invoke<void>("emergency_stop_all"),
  setCommand: (uid: string, cmd: ControlCommand, streaming: boolean, sendOnce: boolean) =>
    invoke<boolean>("set_command", { uid, cmd, streaming, sendOnce }),
  stopStreaming: (uid: string) => invoke<void>("stop_streaming", { uid }),
  setWaveGen: (uid: string, cfg: WaveGenConfig) => invoke<boolean>("set_wave_gen", { uid, cfg }),
  exportMotorsConfig: () => invoke<MotorConfig[]>("export_motors_config"),
  importMotorsConfig: (configs: MotorConfig[]) => invoke<number>("import_motors_config", { configs }),
  clearHistory: (uid: string | null) => invoke<void>("clear_history", { uid }),
  readAllParams: (uid: string) => invoke<boolean>("read_all_params", { uid }),
  writeParamsBatch: (uid: string, entries: ParamWriteEntry[]) =>
    invoke<number>("write_params_batch", { uid, entries }),
  saveParamsToFlash: (uid: string) => invoke<ActionResult>("save_params_to_flash", { uid }),
  clearFrameLog: () => invoke<void>("clear_frame_log"),
  sendRawCan: (canId: number, data: number[], isExt: boolean) =>
    invoke<boolean>("send_raw_can", { canId, data, isExt }),
  getInstallStatus: () => invoke<InstallStatus>("get_install_status"),
  installLocally: (createDesktopShortcut: boolean) =>
    invoke<string>("install_locally", { createDesktopShortcut }),
  uninstallLocally: () => invoke<string>("uninstall_locally"),
  checkForUpdates: () => invoke<UpdateCheckResult>("check_for_updates"),
  downloadAndApplyUpdate: (downloadUrl: string) =>
    invoke<string>("download_and_apply_update", { downloadUrl }),
};
