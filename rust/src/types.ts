/** 与 Rust 后端 1:1 对应的前后端传输数据结构。 */

export type AdapterKind = "damiao_usb2can" | "slcan" | "gs_usb" | "simulator";
export type MotorBrand = "DM" | "DJI" | "RobStride" | "CyberGear" | "LK" | "BM" | "HT04";
export type ControlMode = "idle" | "position" | "velocity" | "torque" | "mit" | "pvt";
export type WaveShape = "sine" | "square" | "triangle";

export interface WaveGenConfig {
  enabled: boolean;
  shape: WaveShape;
  mode: ControlMode;
  amplitude: number;
  offset: number;
  freq_hz: number;
}

export interface SerialPortInfo {
  device: string;
  description: string;
  hwid: string;
  likely_can: boolean;
}

export interface MotorLimits {
  pos_max_rad: number;
  vel_max_rad_s: number;
  torque_max_nm: number;
  kp_max: number;
  kd_max: number;
  safe_vel_rad_s: number;
  safe_torque_nm: number;
}

export interface MotorPreset {
  key: string;
  label: string;
  brand: MotorBrand;
  model: string;
  proto_variant: string;
  default_tx_id: number;
  default_rx_id: number;
  default_master_id: number;
  gear_ratio: number;
  limits: MotorLimits;
  summary: string;
}

export interface ParamSpec {
  address: number;
  code: string;
  label: string;
  value_type: "float" | "uint32" | "uint8";
  writable: boolean;
  unit: string;
  hint: string;
}

export interface BootstrapData {
  presets: MotorPreset[];
  dm_param_specs: ParamSpec[];
  robstride_param_specs: ParamSpec[];
  baudrates: number[];
  ports: SerialPortInfo[];
}

export interface MotorConfig {
  uid: string;
  name: string;
  brand: MotorBrand;
  model: string;
  tx_id: number;
  rx_id: number;
  master_id: number;
  proto_variant: string;
  gear_ratio: number;
  reverse: boolean;
  zero_offset_rad: number;
  limits: MotorLimits;
}

export interface MotorState {
  online: boolean;
  enabled: boolean;
  pos_rad: number;
  raw_pos_rad: number;
  vel_rad_s: number;
  torque_nm: number;
  current_a: number;
  mos_temp_c: number;
  rotor_temp_c: number;
  vbus_v: number;
  raw_ecd: number;
  rounds: number;
  state_code: number;
  state_text: string;
  fault_text: string;
  has_fault: boolean;
  rx_count: number;
  last_rx_time: number;
}

export interface ControlCommand {
  mode: ControlMode;
  target_pos_rad: number;
  target_vel_rad_s: number;
  target_torque_nm: number;
  kp: number;
  kd: number;
  vel_limit_rad_s: number;
  torque_limit_nm: number;
  current_limit_ratio: number;
}

export interface MotorSummary {
  config: MotorConfig;
  state: MotorState;
  command: ControlCommand;
  streaming: boolean;
  wave_gen: WaveGenConfig;
  params: Record<number, number>;
}

export interface ScopeSeries {
  t: number[];
  pos: number[];
  vel: number[];
  torque: number[];
  target: number[];
  target_mode: ControlMode;
}

export interface CanFrame {
  can_id: number;
  data: number[];
  is_ext: boolean;
  is_rtr: boolean;
  direction: string;
  timestamp: number;
  note: string;
}

export interface UiSnapshot {
  connected: boolean;
  adapter_kind: AdapterKind;
  tx_count: number;
  rx_count: number;
  safety_scale: number;
  tx_rate_hz: number;
  motors: MotorSummary[];
  selected_scope: ScopeSeries;
  can_frames: CanFrame[];
}

export interface ActionResult {
  ok: boolean;
  message: string;
}

export interface ParamWriteEntry {
  address: number;
  value: number;
  value_type: string;
}

export interface InstallStatus {
  version: string;
  platform: string;
  current_exe: string;
  install_path: string;
  is_installed_copy: boolean;
  local_install_exists: boolean;
}

export interface UpdateCheckResult {
  current_version: string;
  latest_version: string;
  has_update: boolean;
  release_url: string;
  notes: string;
  asset_name: string | null;
  download_url: string | null;
}
