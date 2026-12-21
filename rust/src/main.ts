import "./styles.css";
import { AmbientBackdrop } from "./ambient";
import { api } from "./api";
import { MotorScope } from "./scope";
import type {
  AdapterKind,
  BootstrapData,
  ControlCommand,
  ControlMode,
  MotorBrand,
  MotorConfig,
  MotorPreset,
  MotorSummary,
  ParamSpec,
  ParamWriteEntry,
  SerialPortInfo,
  UiSnapshot,
  WaveShape,
} from "./types";

const RAD_TO_DEG = 180 / Math.PI;
const DEG_TO_RAD = Math.PI / 180;
const RAD_S_TO_RPM = 60 / (2 * Math.PI);
const RPM_TO_RAD_S = (2 * Math.PI) / 60;

const BRAND_COLORS: Record<MotorBrand, [string, string, string, string]> = {
  DM: ["#1A2945", "#82B6FF", "#DBEAFE", "#1D4ED8"],
  DJI: ["#251D40", "#BAA5FF", "#EDE9FE", "#6D28D9"],
  RobStride: ["#122C2D", "#5EEAD4", "#CCFBF1", "#0F766E"],
  CyberGear: ["#31182A", "#F9A8D4", "#FCE7F3", "#BE185D"],
  LK: ["#2F2110", "#FCD34D", "#FEF3C7", "#B45309"],
  BM: ["#132921", "#6EE7B7", "#D1FAE5", "#047857"],
  HT04: ["#32191A", "#FCA5A5", "#FEE2E2", "#B91C1C"],
};

type PageId = "debug" | "fleet" | "params" | "can" | "guide";
type ModeTab = "pos" | "vel" | "torque" | "mit" | "wave";

function $(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error(`缺少 DOM 元素 #${id}`);
  return el;
}

function escapeHtml(s: string): string {
  return s
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function formatTime(epochSec: number): string {
  const d = new Date(epochSec * 1000);
  const pad = (n: number, w = 2) => String(n).padStart(w, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}.${pad(d.getMilliseconds(), 3)}`;
}

function brandStyle(brand: MotorBrand, dark: boolean): string {
  const [dbg, dfg, lbg, lfg] = BRAND_COLORS[brand];
  return `background:${dark ? dbg : lbg};color:${dark ? dfg : lfg};`;
}

function calcDefaultRx(preset: MotorPreset, txId: number): number {
  if (preset.brand === "DJI") {
    const base = preset.proto_variant.startsWith("gm6020") ? 0x205 : 0x201;
    return base + Math.max(0, txId - 1);
  }
  if (preset.brand === "LK") return 0x140 + txId;
  if (preset.brand === "BM") return 0x96 + txId;
  if (preset.brand === "DM") return 0x10 + (txId & 0x0f);
  if (preset.proto_variant === "private") return txId;
  return preset.default_rx_id;
}

function buildShellHtml(): string {
  return `
  <aside class="nav-rail" id="nav-rail">
    <button class="nav-btn" id="btn-nav-collapse" title="折叠 / 展开左侧导航">
      <span class="nav-icon">☰</span><span class="nav-label">导航栏</span>
    </button>
    <button class="nav-btn active" data-page="debug"><span class="nav-icon">◎</span><span class="nav-label">单机调试</span></button>
    <button class="nav-btn" data-page="fleet"><span class="nav-icon">▦</span><span class="nav-label">多机总控</span></button>
    <button class="nav-btn" data-page="params"><span class="nav-icon">⚙</span><span class="nav-label">参数配置</span></button>
    <button class="nav-btn" data-page="can"><span class="nav-icon">⌘</span><span class="nav-label">CAN 分析</span></button>
    <div class="nav-spacer"></div>
    <button class="nav-btn" data-page="guide"><span class="nav-icon">?</span><span class="nav-label">新手指南</span></button>
    <button class="nav-btn" id="btn-open-install"><span class="nav-icon">⇩</span><span class="nav-label">安装 / 更新</span></button>
    <button class="nav-btn" id="btn-toggle-theme"><span class="nav-icon">◐</span><span class="nav-label">深空 / 冷晶</span></button>
  </aside>

  <main class="shell">
    <header class="prism-card top-bar">
      <svg id="rotor-logo" width="30" height="30" viewBox="0 0 64 64" title="Just A Frame 实时转子微标">
        <defs>
          <linearGradient id="logo-bg" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#181E2E"/><stop offset="100%" stop-color="#090B12"/>
          </linearGradient>
        </defs>
        <rect x="3" y="3" width="58" height="58" rx="14" fill="url(#logo-bg)" stroke="#58C4F6" stroke-width="2.2"/>
        <path d="M13 21V15a2 2 0 0 1 2-2h6M43 13h6a2 2 0 0 1 2 2v6M13 43v6a2 2 0 0 0 2 2h6M43 51h6a2 2 0 0 0 2-2v-6"
          fill="none" stroke="#E6EEFF" stroke-width="2.3" stroke-linecap="round"/>
        <circle cx="32" cy="32" r="15" fill="#0E121C" stroke="rgba(148,179,232,0.45)" stroke-width="1.5"/>
        <g id="rotor-group" transform="rotate(24 32 32)">
          <circle cx="32" cy="32" r="12.5" fill="none" stroke="#58C4F6" stroke-width="2.8" stroke-dasharray="10 3"/>
          <line x1="32" y1="20" x2="32" y2="32" stroke="#E6EEFF" stroke-width="2.6" stroke-linecap="round"/>
          <line x1="42.4" y1="38" x2="32" y2="32" stroke="#E6EEFF" stroke-width="2.6" stroke-linecap="round"/>
          <line x1="21.6" y1="38" x2="32" y2="32" stroke="#E6EEFF" stroke-width="2.6" stroke-linecap="round"/>
          <circle cx="32" cy="32" r="4.2" fill="#F8FAFF" stroke="#58C4F6" stroke-width="1.5"/>
        </g>
      </svg>
      <span class="brand-title">Just A Frame</span>
      <span class="ver-pill mono">Motor Studio · Rust</span>

      <div class="conn-status">
        <span class="pulse-dot" id="conn-dot"></span>
        <span id="conn-badge">未连接</span>
      </div>

      <div class="segment-bar" id="unit-segment">
        <button class="seg-btn active" data-val="deg">度 ° / RPM</button>
        <button class="seg-btn" data-val="rad">rad / rad·s⁻¹</button>
      </div>

      <div class="segment-bar" id="fx-segment">
        <button class="seg-btn active" data-val="full">完整光效</button>
        <button class="seg-btn" data-val="eco">静默</button>
      </div>

      <div class="top-spacer"></div>

      <span class="safety-caption">安全出力</span>
      <input class="safety-slider" id="safety-slider" type="range" min="10" max="100" value="40" title="全局安全出力上限（按比例缩放力矩/电流指令）"/>
      <span class="safety-badge mono" id="safety-badge">40% 保护</span>

      <button class="pill-btn danger" id="btn-estop" title="全局急停：立即停止全部定时下发并失能所有电机（空格键）">⏻ 急停 (Space)</button>
      <button class="icon-btn" id="btn-toggle-side" title="折叠 / 展开右侧设备与电机栏">◫</button>
    </header>

    <div class="body-row">
      <div class="page-host">
        <!-- Page 0: 单机调试 -->
        <section class="page active" id="page-debug">
          <div class="telemetry-grid">
            <div class="prism-card tele-card" style="--accent:#58C4F6">
              <div class="muted-cap">当前位置</div>
              <div class="tele-val-row"><span class="tele-val mono" id="tele-pos-val">--</span><span class="tele-unit mono" id="tele-pos-unit">°</span></div>
              <div class="muted-cap mono" id="tele-pos-sub"></div>
            </div>
            <div class="prism-card tele-card" style="--accent:#4CC39A">
              <div class="muted-cap">当前转速</div>
              <div class="tele-val-row"><span class="tele-val mono" id="tele-vel-val">--</span><span class="tele-unit mono" id="tele-vel-unit">RPM</span></div>
              <div class="muted-cap mono" id="tele-vel-sub"></div>
            </div>
            <div class="prism-card tele-card" style="--accent:#F2B84B">
              <div class="muted-cap">输出力矩 / 电流</div>
              <div class="tele-val-row"><span class="tele-val mono" id="tele-tau-val">--</span><span class="tele-unit mono">N·m</span></div>
              <div class="muted-cap mono" id="tele-tau-sub"></div>
            </div>
            <div class="prism-card tele-card" id="tele-temp-card" style="--accent:#9B72CB">
              <div class="muted-cap">驱动 / 线圈温度</div>
              <div class="tele-val-row"><span class="tele-val mono" id="tele-temp-val">--</span><span class="tele-unit mono">℃</span></div>
              <div class="muted-cap mono" id="tele-temp-sub">MOS / 线圈</div>
            </div>
            <div class="prism-card tele-card" id="tele-state-card" style="--accent:#669DF6">
              <div class="muted-cap">状态与诊断</div>
              <div class="tele-val-row"><span class="tele-val" id="tele-state-val" style="font-size:17px">--</span><span class="tele-unit" id="tele-state-unit">离线</span></div>
              <div class="muted-cap" id="tele-state-sub">正常</div>
            </div>
          </div>

          <div class="prism-card scope-card">
            <div class="scope-toolbar">
              <strong style="font-size:13.5px">实时波形示波器</strong>
              <button class="pill-btn sm primary active" id="pill-pos">● 位置</button>
              <button class="pill-btn sm success active" id="pill-vel">● 速度</button>
              <button class="pill-btn sm warning active" id="pill-tau">● 力矩/电流</button>
              <button class="pill-btn sm active" id="pill-target" title="显示目标参考虚线">--- 目标</button>
              <div class="top-spacer"></div>
              <button class="pill-btn sm scope-win" data-span="2">2s</button>
              <button class="pill-btn sm scope-win" data-span="5">5s</button>
              <button class="pill-btn sm scope-win" data-span="10">10s</button>
              <button class="pill-btn sm scope-win active" data-span="all">全部</button>
              <button class="icon-btn" id="btn-scope-pause" title="暂停 / 继续波形刷新">⏸</button>
              <button class="icon-btn" id="btn-scope-fit" title="自动适配视野（或双击画布复位）">⛶</button>
              <button class="icon-btn" id="btn-scope-csv" title="导出当前波形为 CSV 文件">⇩</button>
              <button class="icon-btn" id="btn-scope-clear" title="清空当前波形历史">⌫</button>
            </div>
            <div class="scope-canvas-wrap"><canvas id="scope-canvas"></canvas></div>
          </div>

          <div class="prism-card quick-card">
            <button class="pill-btn success" id="btn-enable">▶ 使能</button>
            <button class="pill-btn muted" id="btn-disable">⏸ 失能</button>
            <button class="pill-btn warning" id="btn-zero">⌖ 标定零点</button>
            <button class="pill-btn" id="btn-clear-err">✕ 清错</button>
            <div class="top-spacer"></div>
            <button class="pill-btn" id="btn-go-home">⌂ 回 0°</button>
            <span class="muted-cap">点动</span>
            <input type="number" id="jog-step" value="15" min="1" max="90" step="1" style="width:74px" class="mono"/>
            <span class="muted-cap">°</span>
            <button class="pill-btn" id="btn-jog-neg">◀ 反转</button>
            <button class="pill-btn" id="btn-jog-pos">正转 ▶</button>
          </div>

          <div class="prism-card ctrl-card">
            <div class="ctrl-row">
              <div class="segment-bar" id="mode-segment">
                <button class="seg-btn active" data-mode="pos">位置控制</button>
                <button class="seg-btn" data-mode="vel">速度控制</button>
                <button class="seg-btn" data-mode="torque">力矩 / 电流</button>
                <button class="seg-btn" data-mode="mit">MIT / PVT 高级</button>
                <button class="seg-btn" data-mode="wave">信号发生器</button>
              </div>
            </div>

            <div class="mode-pane active" id="pane-pos">
              <div class="ctrl-row">
                <span id="pos-target-lbl">目标角度 (°)</span>
                <input type="number" id="pos-spin" value="0" min="-720" max="720" step="5" style="width:108px" class="mono"/>
                <input type="range" id="pos-slider" min="-1800" max="1800" value="0"/>
                <span id="pos-vlim-lbl">限速 (RPM)</span>
                <input type="number" id="pos-vlim-spin" value="30" min="1" max="300" step="1" style="width:94px" class="mono"/>
              </div>
              <div class="ctrl-row">
                <span class="muted-cap">快捷目标</span>
                ${[-180, -90, -45, 0, 45, 90, 180]
                  .map((d) => `<button class="pill-btn sm quick-deg" data-deg="${d}">${d === 0 ? "0°" : `${d > 0 ? "+" : ""}${d}°`}</button>`)
                  .join("")}
              </div>
            </div>

            <div class="mode-pane" id="pane-vel">
              <div class="ctrl-row">
                <span id="vel-target-lbl">目标转速 (RPM)</span>
                <input type="number" id="vel-spin" value="0" min="-300" max="300" step="5" style="width:108px" class="mono"/>
                <input type="range" id="vel-slider" min="-1000" max="1000" value="0"/>
              </div>
              <div class="ctrl-row">
                <span class="muted-cap">快捷转速</span>
                ${[-60, -30, -10, 0, 10, 30, 60]
                  .map((r) => `<button class="pill-btn sm quick-rpm" data-rpm="${r}">${r === 0 ? "停车 0" : `${r > 0 ? "+" : ""}${r} RPM`}</button>`)
                  .join("")}
              </div>
            </div>

            <div class="mode-pane" id="pane-torque">
              <div class="warn-banner">安全提示：力矩/电流模式下空载电机会持续加速，请保持顶部【安全出力】在较低比例。</div>
              <div class="ctrl-row">
                <span>目标力矩 / 电流 (N·m 或 A):</span>
                <input type="number" id="tau-spin" value="0" min="-50" max="50" step="0.2" style="width:110px" class="mono"/>
                <button class="pill-btn sm" id="btn-tau-zero">归零 0</button>
              </div>
            </div>

            <div class="mode-pane" id="pane-mit">
              <div class="mit-grid">
                <div class="mit-cell"><label>位置 P</label><input type="number" id="mit-p" value="0" step="0.1" class="mono"/></div>
                <div class="mit-cell"><label>速度 V</label><input type="number" id="mit-v" value="0" step="0.1" class="mono"/></div>
                <div class="mit-cell"><label>刚度 Kp</label><input type="number" id="mit-kp" value="12" min="0" max="5000" step="1" class="mono"/></div>
                <div class="mit-cell"><label>阻尼 Kd</label><input type="number" id="mit-kd" value="1.0" min="0" max="100" step="0.1" class="mono"/></div>
                <div class="mit-cell"><label>前馈 T_ff</label><input type="number" id="mit-tff" value="0" min="-120" max="120" step="0.1" class="mono"/></div>
                <div class="mit-cell">
                  <label class="switch-label" style="min-width:auto"><input type="checkbox" id="pvt-switch"/>达妙 PVT 0x300</label>
                </div>
              </div>
              <div class="ctrl-row">
                <span class="muted-cap">刚度预设</span>
                <button class="pill-btn sm mit-preset" data-kp="6" data-kd="0.8">柔顺防撞 6/0.8</button>
                <button class="pill-btn sm mit-preset" data-kp="20" data-kd="1.5">常规调试 20/1.5</button>
                <button class="pill-btn sm mit-preset" data-kp="60" data-kd="2.5">高刚度 60/2.5</button>
                <button class="pill-btn sm mit-preset" data-kp="0" data-kd="1.5">纯阻尼 0/1.5</button>
              </div>
            </div>

            <div class="mode-pane" id="pane-wave">
              <div class="ctrl-row">
                <span class="muted-cap">波形</span>
                <select id="wave-shape">
                  <option value="sine">正弦波 Sine</option>
                  <option value="square">方波阶跃 Square</option>
                  <option value="triangle">三角波 Triangle</option>
                </select>
                <span class="muted-cap">通道</span>
                <select id="wave-mode">
                  <option value="position">位置跟踪</option>
                  <option value="velocity">速度跟踪</option>
                  <option value="torque">力矩激励</option>
                </select>
                <span class="muted-cap">幅值</span>
                <input type="number" id="wave-amp" value="45" step="5" style="width:78px" class="mono"/>
                <span class="muted-cap">偏置</span>
                <input type="number" id="wave-off" value="0" step="5" style="width:74px" class="mono"/>
                <span class="muted-cap">频率</span>
                <input type="number" id="wave-freq" value="0.5" min="0.05" max="10" step="0.1" style="width:72px" class="mono"/>
                <span class="muted-cap">Hz</span>
                <button class="pill-btn sm primary" id="btn-wave-toggle">▶ 启动波形</button>
              </div>
            </div>

            <div class="divider"></div>
            <div class="ctrl-row">
              <label class="switch-label"><input type="checkbox" id="stream-switch" checked/>持续定时发送</label>
              <span class="muted-cap">频率</span>
              <input type="number" id="rate-spin" value="50" min="5" max="200" step="5" style="width:76px" class="mono"/>
              <span class="muted-cap">Hz</span>
              <div class="top-spacer"></div>
              <button class="pill-btn muted" id="btn-stop-stream">⏸ 停止发送</button>
              <button class="pill-btn primary" id="btn-send-cmd">➤ 执行 / 更新目标</button>
            </div>
          </div>
        </section>

        <!-- Page 1: 多机总控 -->
        <section class="page" id="page-fleet">
          <div class="prism-card table-card">
            <div class="card-head">
              <strong style="font-size:15px">多电机总控台</strong>
              <div class="ctrl-row">
                <button class="pill-btn success" id="btn-enable-all">▶ 全部使能</button>
                <button class="pill-btn muted" id="btn-disable-all">⏸ 全部失能</button>
                <button class="pill-btn" id="btn-soft-zero-all">⌖ 批量软件归零</button>
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr><th>名称</th><th>品牌/型号</th><th>发送/反馈 ID</th><th>在线</th><th>运行状态</th><th>当前位置</th><th>当前转速</th><th>力矩/电流</th><th>温度 / 故障诊断</th></tr>
                </thead>
                <tbody id="fleet-tbody"></tbody>
              </table>
            </div>
            <div class="muted-cap">双击任意电机行即可切回【单机调试】页进行精细控制与实时波形观测。</div>
          </div>
        </section>

        <!-- Page 2: 参数配置 -->
        <section class="page" id="page-params">
          <div class="prism-card table-card">
            <div class="card-head">
              <strong style="font-size:15px" id="param-title">电机内部参数设置</strong>
              <div class="ctrl-row">
                <button class="pill-btn primary" id="btn-read-params">↻ 读取全部参数</button>
                <button class="pill-btn" id="btn-write-params">➤ 写入修改项</button>
                <button class="pill-btn warning" id="btn-save-flash">⛁ 存入 Flash</button>
              </div>
            </div>
            <div class="warn-banner">提示：支持达妙 0x7FF 与灵足私有协议参数读写。修改后需先失能再点击【存入 Flash】方可掉电保存；切勿随意改动波特率。</div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr><th>寄存器地址</th><th>参数名</th><th>中文说明</th><th>当前值（可编辑）</th><th>单位</th><th>填写说明</th></tr>
                </thead>
                <tbody id="param-tbody"></tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- Page 3: CAN 分析 -->
        <section class="page" id="page-can">
          <div class="prism-card table-card">
            <div class="card-head">
              <strong style="font-size:15px">CAN 实时报文分析仪</strong>
              <div class="ctrl-row">
                <input type="text" id="can-filter" placeholder="按 ID 过滤，如 0x201" style="width:168px" class="mono"/>
                <select id="can-dir-filter" style="width:86px">
                  <option value="ALL">全部方向</option>
                  <option value="TX">仅 TX</option>
                  <option value="RX">仅 RX</option>
                </select>
                <button class="pill-btn sm" id="btn-can-pause">⏸ 暂停滚动</button>
                <button class="pill-btn sm" id="btn-can-csv" title="导出当前 CAN 抓包为 CSV">⇩ CSV</button>
                <button class="pill-btn sm muted" id="btn-can-clear">⌫ 清空</button>
              </div>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr><th>时间</th><th>方向</th><th>CAN ID</th><th>类型</th><th>数据 (HEX)</th><th>自动解码说明</th></tr>
                </thead>
                <tbody id="can-tbody"></tbody>
              </table>
            </div>
          </div>
          <div class="prism-card quick-card">
            <strong>手动发帧</strong>
            <span class="muted-cap">ID</span>
            <input type="text" id="raw-tx-id" value="0x01" style="width:96px" class="mono"/>
            <label class="switch-label"><input type="checkbox" id="raw-tx-ext"/>扩展帧</label>
            <span class="muted-cap">数据</span>
            <input type="text" id="raw-tx-data" value="FF FF FF FF FF FF FF FD" style="flex:1;min-width:160px" class="mono"/>
            <span class="muted-cap">周期</span>
            <input type="number" id="raw-tx-period" value="100" min="10" max="10000" step="10" style="width:74px" class="mono" title="循环发送周期（毫秒）"/>
            <span class="muted-cap">ms</span>
            <button class="pill-btn sm" id="btn-raw-loop">↻ 循环发送</button>
            <button class="pill-btn primary" id="btn-raw-send">➤ 发送</button>
          </div>
          <div class="prism-card quick-card" style="padding:7px 14px">
            <span class="muted-cap">快捷模板</span>
            <button class="pill-btn sm can-tpl" data-id="0x01" data-ext="0" data-hex="FF FF FF FF FF FF FF FC">达妙使能</button>
            <button class="pill-btn sm can-tpl" data-id="0x01" data-ext="0" data-hex="FF FF FF FF FF FF FF FD">达妙失能</button>
            <button class="pill-btn sm can-tpl" data-id="0x01" data-ext="0" data-hex="FF FF FF FF FF FF FF FE">达妙标零</button>
            <button class="pill-btn sm can-tpl" data-id="0x01" data-ext="0" data-hex="FF FF FF FF FF FF FF FB">达妙清错</button>
            <button class="pill-btn sm can-tpl" data-id="0x7FF" data-ext="0" data-hex="01 00 33 15 00 00 00 00">达妙读PMAX</button>
            <button class="pill-btn sm can-tpl" data-id="0x0000FD7F" data-ext="1" data-hex="00 00 00 00 00 00 00 00">灵足GET_ID</button>
            <button class="pill-btn sm can-tpl" data-id="0x0300FD7F" data-ext="1" data-hex="00 00 00 00 00 00 00 00">灵足使能</button>
            <button class="pill-btn sm can-tpl" data-id="0x0400FD7F" data-ext="1" data-hex="00 00 00 00 00 00 00 00">灵足失能</button>
            <button class="pill-btn sm can-tpl" data-id="0x0600FD7F" data-ext="1" data-hex="01 00 00 00 00 00 00 00">灵足设零</button>
            <button class="pill-btn sm can-tpl" data-id="0x200" data-ext="0" data-hex="00 00 00 00 00 00 00 00">大疆0x200零电流</button>
            <button class="pill-btn sm can-tpl" data-id="0x1FE" data-ext="0" data-hex="00 00 00 00 00 00 00 00">GM6020零电流</button>
            <button class="pill-btn sm can-tpl" data-id="0x141" data-ext="0" data-hex="9C 00 00 00 00 00 00 00">瓴控读状态</button>
            <button class="pill-btn sm can-tpl" data-id="0x105" data-ext="0" data-hex="09 09 09 09 09 09 09 09">本末全失能</button>
          </div>
        </section>

        <!-- Page 4: 新手指南 -->
        <section class="page" id="page-guide">
          <div class="prism-card guide-card">
            <h2>Just A Frame · RM Motor Studio 新手 1 分钟上手指南</h2>
            <div class="warn-banner"><b>安全第一：</b>任何时候电机异常转动，立刻按键盘 <b>空格键 (Space)</b> 或点击右上角红色 <b>【急停 (Space)】</b>。</div>
            <h3>一、接线与连接（3 步）</h3>
            <ol>
              <li>确认电源正负极并给电机供电（常用 24V，切勿反接）。</li>
              <li>连接达妙 USB2CAN：<b>CAN_H 接 CAN_H，CAN_L 接 CAN_L</b>（总线两端建议接 120Ω 终端电阻）。</li>
              <li>右侧默认已选中 <b>达妙 USB2CAN</b> 与 <b>1 Mbps</b>，点刷新选好 COM 口 → <b>连接设备</b> → <b>一键扫描</b>（无硬件可切内置仿真演示）。</li>
            </ol>
            <h3>二、安全标定零点</h3>
            <ol>
              <li>点击橙色 <b>标定零点</b> 按钮，软件将自动先失能电机。</li>
              <li>用手将机构摆到机械零位并保持静止。</li>
              <li>确认写入零点：达妙 / 灵足 / 小米 / 海泰支持掉电保存硬件零点；大疆 / 瓴控支持软件零点偏置。</li>
            </ol>
            <h3>三、常用电机默认 CAN ID 对照</h3>
            <div class="table-wrap" style="margin-top:8px">
              <table>
                <thead><tr><th>品牌 / 型号</th><th>默认发送 ID</th><th>默认反馈 ID</th><th>核心功能</th></tr></thead>
                <tbody>
                  <tr><td>达妙 DM-J4310 / J8009 / J6248P / H6215</td><td class="mono">0x01</td><td class="mono">0x11</td><td>MIT / 位置速度 / 速度 / PVT / 硬件标零 / CAN 改参</td></tr>
                  <tr><td>大疆 M3508(C620) / M2006(C610)</td><td class="mono">#1 ~ #8 (0x200 / 0x1FF)</td><td class="mono">0x201 ~ 0x208</td><td>内置上位机软闭环，可直接给定角度或转速</td></tr>
                  <tr><td>大疆 GM6020</td><td class="mono">#1 ~ #7 (0x1FE / 0x2FE)</td><td class="mono">0x205 ~ 0x20B</td><td>电流模式 / 电压模式</td></tr>
                  <tr><td>灵足 RS00~RS06 / 小米 CyberGear</td><td class="mono">0x7F (127)</td><td>29 位扩展帧</td><td>MIT 运控 / 硬件标零 / 参数读写与保存</td></tr>
                  <tr><td>瓴控 MF9025 / 本末 M1502D / 海泰 HT04</td><td class="mono">#1~#8 或 0x01</td><td class="mono">0x141+ / 0x97+ / 0x00</td><td>使能 / 失能 / 速度位置与力矩测试</td></tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </div>

      <!-- 右侧设备与电机停靠栏 -->
      <aside class="right-sidebar" id="right-sidebar">
        <div class="prism-card conn-card">
          <div class="card-head">
            <span class="card-title">USB-CAN 设备</span>
            <span class="muted-cap" id="theme-tag">Obsidian 深空</span>
          </div>
          <span class="muted-cap">适配器类型</span>
          <select id="adapter-select">
            <option value="damiao_usb2can">达妙 USB2CAN（串口 921600）</option>
            <option value="slcan">通用 SLCAN / CANable（串口）</option>
            <option value="gs_usb">GS_USB / CandleLight（免串口）</option>
            <option value="simulator">内置仿真演示（免硬件）</option>
          </select>
          <span class="muted-cap">串口 / 通道</span>
          <div class="field-row">
            <select id="port-select" style="flex:1;min-width:0"></select>
            <button class="icon-btn" id="btn-refresh-ports" title="刷新串口列表">↻</button>
          </div>
          <div class="field-row">
            <span class="muted-cap">CAN 波特率</span>
            <select id="baud-select" style="flex:1">
              <option value="1000000">1 Mbps (推荐)</option>
              <option value="500000">500 kbps</option>
              <option value="250000">250 kbps</option>
              <option value="125000">125 kbps</option>
            </select>
          </div>
          <button class="pill-btn primary" id="btn-connect" style="height:36px">▶ 连接设备</button>
        </div>

        <div class="prism-card motor-list-card">
          <div class="card-head">
            <span class="card-title">电机列表</span>
            <span class="muted-cap" id="motor-count">0 台</span>
          </div>
          <div class="field-row">
            <button class="pill-btn sm" id="btn-scan" style="flex:1" title="安全探测总线在线电机（不触发转动）">⌕ 一键扫描</button>
            <button class="pill-btn sm primary" id="btn-add-motor" style="flex:1">+ 添加</button>
          </div>
          <div class="motor-scroll" id="motor-list">
            <div class="muted-cap" style="text-align:center;padding:24px 8px">暂无电机<br/>连接后点击【一键扫描】或【添加】</div>
          </div>
          <div class="field-row">
            <button class="pill-btn sm muted" id="btn-remove-motor" style="flex:1">移除选中</button>
            <button class="pill-btn sm muted" id="btn-all-off" style="flex:1">全部失能</button>
          </div>
          <div class="field-row">
            <button class="pill-btn sm" id="btn-export-rig" style="flex:1" title="导出当前整车电机列表为 JSON">⇩ 导出台架</button>
            <button class="pill-btn sm" id="btn-import-rig" style="flex:1" title="从 JSON 文件一键恢复电机列表">⇧ 导入台架</button>
            <input type="file" id="rig-file-input" accept=".json" style="display:none"/>
          </div>
        </div>
      </aside>
    </div>

    <footer class="prism-card bottom-bar">
      <span id="status-lbl">插入达妙 USB2CAN 后点击右侧【刷新】选择串口并【连接设备】（无硬件可切内置仿真演示）</span>
      <span class="mono" id="stats-lbl">60 FPS  |  TX 0 · RX 0</span>
    </footer>
  </main>

  <!-- 添加电机弹窗 -->
  <div class="modal-backdrop" id="modal-add">
    <div class="modal-panel">
      <strong style="font-size:16px">添加电机</strong>
      <div style="padding:8px 11px;border-radius:10px;background:var(--pill-active-bg);border:1px solid var(--pill-active-border);font-size:12px">
        选择型号预设并核对电机 ID，协议量程与保守安全限幅将自动填入。
      </div>
      <div class="form-grid">
        <label>电机型号:</label><select id="add-preset"></select>
        <label class="muted-cap">参数说明:</label><div class="muted-cap" id="add-summary"></div>
        <label>显示名称:</label><input type="text" id="add-name"/>
        <label>电机 / 发送 ID:</label><input type="text" id="add-tx" class="mono"/>
        <label>反馈 CAN ID:</label><input type="text" id="add-rx" class="mono"/>
        <label>方向反转:</label><label class="switch-label"><input type="checkbox" id="add-reverse"/>反转电机正方向</label>
        <label>安全出力上限:</label><input type="number" id="add-safe-tau" min="0.2" max="120" step="0.5" class="mono"/>
      </div>
      <div class="modal-actions">
        <button class="pill-btn muted" id="add-cancel">取消</button>
        <button class="pill-btn primary" id="add-confirm">确认添加</button>
      </div>
    </div>
  </div>

  <!-- 安全标零向导弹窗 -->
  <div class="modal-backdrop" id="modal-zero">
    <div class="modal-panel">
      <strong style="font-size:16px" id="zero-title">安全标定零点</strong>
      <div class="warn-banner" style="line-height:1.65">
        <b>操作前 3 步确认：</b><br/>
        1. 确认后软件将<b>先自动失能电机</b>，确保输出轴完全放松。<br/>
        2. 请手动将机构摆放到设计<b>机械零位</b>并扶稳保持静止。<br/>
        3. 标零完成后，当前位置将立刻归零至 <b>0.00°</b>。
      </div>
      <div class="ctrl-row">
        <span>当前实时角度：</span>
        <strong class="mono" id="zero-cur-deg" style="font-size:18px;color:var(--primary-glow)">0.00°</strong>
      </div>
      <label class="switch-label"><input type="radio" name="zero-mode" id="zero-hw" checked/>写入电机内部硬件零点（掉电保存：达妙 / 灵足 / 小米 / 海泰）</label>
      <label class="switch-label"><input type="radio" name="zero-mode" id="zero-sw"/>仅记录软件零点偏置（不写 Flash：大疆 / 瓴控或临时测试）</label>
      <div class="modal-actions">
        <button class="pill-btn muted" id="zero-cancel">取消</button>
        <button class="pill-btn warning" id="zero-confirm">确认当前位置为零点</button>
      </div>
    </div>
  </div>

  <!-- Flash 写入确认弹窗 -->
  <div class="modal-backdrop" id="modal-flash">
    <div class="modal-panel" style="width:420px">
      <strong style="font-size:16px">确认存入 Flash</strong>
      <div id="flash-desc" style="line-height:1.6;color:var(--text-secondary)"></div>
      <div class="modal-actions">
        <button class="pill-btn muted" id="flash-cancel">取消</button>
        <button class="pill-btn warning" id="flash-confirm">确认写入</button>
      </div>
    </div>
  </div>

  <!-- 可选本地安装与在线更新弹窗 -->
  <div class="modal-backdrop" id="modal-install">
    <div class="modal-panel" style="width:520px">
      <strong style="font-size:16px">本地安装与在线更新 · v0.6.3.1</strong>
      <div id="install-status-box" style="padding:9px 12px;border-radius:10px;background:var(--well);border:1px solid var(--border);font-size:12px;line-height:1.65">
        正在读取本机安装状态...
      </div>
      <div class="ctrl-row">
        <label class="switch-label"><input type="checkbox" id="install-desktop-chk" checked/>创建桌面快捷方式 / Desktop Entry</label>
      </div>
      <div class="ctrl-row">
        <button class="pill-btn primary" id="btn-do-install">⬇ 安装到本地（保留便携版）</button>
        <button class="pill-btn muted" id="btn-do-uninstall">✕ 卸载本地安装</button>
      </div>
      <div class="divider"></div>
      <div class="ctrl-row">
        <strong style="font-size:13.5px">GitHub Release 在线更新</strong>
        <div class="top-spacer"></div>
        <button class="pill-btn sm" id="btn-check-update">↻ 检查更新</button>
      </div>
      <div id="update-info-box" class="muted-cap" style="line-height:1.6">点击【检查更新】从 GitHub 获取最新 Windows / Linux 版本。</div>
      <div class="modal-actions">
        <button class="pill-btn primary" id="btn-apply-update" style="display:none">⚡ 立即下载并更新重启</button>
        <button class="pill-btn muted" id="install-close">关闭</button>
      </div>
    </div>
  </div>

  <div class="toast-stack" id="toast-stack"></div>
  `;
}

class StudioApp {
  private bootstrap: BootstrapData | null = null;
  private snapshot: UiSnapshot | null = null;
  private selectedUid: string | null = null;
  private activePage: PageId = "debug";
  private activeMode: ModeTab = "pos";
  private useDegRpm = true;
  private dark = true;
  private canPaused = false;
  private scopePaused = false;
  private lastParamUid: string | null = null;
  private lastConnected = false;
  private renderedMotorKey = "";
  private idleRotorDeg = 24;
  private uiTick = 0;
  private syncingSlider = false;
  private polling = false;
  private rawLoopTimer: number | null = null;
  private rawLoopCount = 0;
  private pendingUpdateUrl: string | null = null;
  private readonly backdrop: AmbientBackdrop;
  private readonly scope: MotorScope;

  constructor() {
    $("app").innerHTML = buildShellHtml();
    this.backdrop = new AmbientBackdrop($("ambient-backdrop") as HTMLCanvasElement);
    this.scope = new MotorScope($("scope-canvas") as HTMLCanvasElement);
    this.bindUi();
    this.initSpringSegments();
    this.initPrismCardGlow();
    void this.init();
  }

  /** 为所有分段条注入 GPU 弹簧滑块，切换时呈现平滑物理过冲。 */
  private initSpringSegments(): void {
    const syncBar = (bar: HTMLElement) => {
      let thumb = bar.querySelector<HTMLElement>(":scope > .seg-thumb");
      if (!thumb) {
        thumb = document.createElement("div");
        thumb.className = "seg-thumb";
        bar.prepend(thumb);
      }
      const active = bar.querySelector<HTMLElement>(".seg-btn.active");
      if (!active) return;
      thumb.style.width = `${active.offsetWidth}px`;
      thumb.style.transform = `translateX(${active.offsetLeft}px)`;
    };

    const bars = Array.from(document.querySelectorAll<HTMLElement>(".segment-bar"));
    const syncAll = () => bars.forEach(syncBar);
    requestAnimationFrame(syncAll);
    window.addEventListener("resize", syncAll);
    for (const bar of bars) {
      bar.addEventListener("click", () => requestAnimationFrame(() => syncBar(bar)));
    }
  }

  /** 单次事件委托驱动棱镜卡片鼠标跟随高光。 */
  private initPrismCardGlow(): void {
    document.addEventListener(
      "mousemove",
      (ev) => {
        const card = (ev.target as HTMLElement | null)?.closest<HTMLElement>(".prism-card");
        if (!card) return;
        const rect = card.getBoundingClientRect();
        card.style.setProperty("--mx", `${ev.clientX - rect.left}px`);
        card.style.setProperty("--my", `${ev.clientY - rect.top}px`);
      },
      { passive: true },
    );
  }

  private async init(): Promise<void> {
    try {
      this.bootstrap = await api.getBootstrap();
      this.populatePorts(this.bootstrap.ports);
      this.populatePresets(this.bootstrap.presets);
      await api.setSafetyScale(0.4);
    } catch (err) {
      this.toast("初始化失败", String(err), "error");
    }
    window.setInterval(() => {
      void this.pollSnapshot();
    }, 33);
  }

  private toast(title: string, content: string, tone: "info" | "success" | "warning" | "error" = "info"): void {
    const stack = $("toast-stack");
    const div = document.createElement("div");
    div.className = `toast ${tone}`;
    div.innerHTML = `<strong>${escapeHtml(title)}</strong><span>${escapeHtml(content)}</span>`;
    stack.appendChild(div);
    window.setTimeout(() => div.remove(), tone === "error" ? 3800 : 2400);
  }

  private selectedMotor(): MotorSummary | undefined {
    return this.snapshot?.motors.find((m) => m.config.uid === this.selectedUid);
  }

  private currentParamSpecs(m: MotorSummary): ParamSpec[] {
    if (!this.bootstrap) return [];
    if (m.config.brand === "DM") return this.bootstrap.dm_param_specs;
    if (m.config.brand === "RobStride" && m.config.proto_variant === "private") {
      return this.bootstrap.robstride_param_specs;
    }
    return [];
  }

  private requireSelected(): MotorSummary | null {
    if (!this.snapshot?.connected) {
      this.toast("未连接设备", "请先点击右侧【连接设备】", "warning");
      return null;
    }
    const m = this.selectedMotor();
    if (!m) {
      this.toast("未选择电机", "请先扫描或添加至少一台电机", "warning");
      return null;
    }
    return m;
  }

  private populatePorts(ports: SerialPortInfo[]): void {
    const sel = $("port-select") as HTMLSelectElement;
    sel.innerHTML = "";
    if (ports.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "未发现串口（可切仿真演示）";
      sel.appendChild(opt);
      return;
    }
    for (const p of ports) {
      const opt = document.createElement("option");
      opt.value = p.device;
      opt.textContent = `${p.likely_can ? "★ " : ""}${p.device} · ${p.description}`;
      sel.appendChild(opt);
    }
  }

  private populatePresets(presets: MotorPreset[]): void {
    const sel = $("add-preset") as HTMLSelectElement;
    sel.innerHTML = "";
    for (const p of presets) {
      const opt = document.createElement("option");
      opt.value = p.key;
      opt.textContent = p.label;
      sel.appendChild(opt);
    }
    this.syncAddModalPreset();
  }

  private syncAddModalPreset(): void {
    if (!this.bootstrap) return;
    const key = ($("add-preset") as HTMLSelectElement).value;
    const p = this.bootstrap.presets.find((x) => x.key === key);
    if (!p) return;
    $("add-summary").textContent = p.summary;
    ($("add-name") as HTMLInputElement).value = `${p.model} #${p.default_tx_id}`;
    const isDec = p.brand === "DJI" || p.brand === "LK" || p.brand === "BM";
    ($("add-tx") as HTMLInputElement).value = isDec ? String(p.default_tx_id) : `0x${p.default_tx_id.toString(16).toUpperCase()}`;
    ($("add-rx") as HTMLInputElement).value = `0x${p.default_rx_id.toString(16).toUpperCase()}`;
    ($("add-safe-tau") as HTMLInputElement).value = String(p.limits.safe_torque_nm);
    ($("add-reverse") as HTMLInputElement).checked = false;
  }

  private switchPage(page: PageId): void {
    this.activePage = page;
    document.querySelectorAll<HTMLButtonElement>(".nav-btn[data-page]").forEach((b) => {
      b.classList.toggle("active", b.dataset.page === page);
    });
    document.querySelectorAll<HTMLElement>(".page").forEach((el) => {
      el.classList.toggle("active", el.id === `page-${page}`);
    });
    if (page === "params") {
      this.rebuildParamTable(true);
    }
  }

  private switchMode(mode: ModeTab): void {
    this.activeMode = mode;
    document.querySelectorAll<HTMLButtonElement>("#mode-segment .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    document.querySelectorAll<HTMLElement>(".mode-pane").forEach((p) => {
      p.classList.toggle("active", p.id === `pane-${mode}`);
    });
  }

  private bindUi(): void {
    // 导航切换与折叠
    $("btn-nav-collapse").addEventListener("click", () => {
      $("nav-rail").classList.toggle("collapsed");
    });
    document.querySelectorAll<HTMLButtonElement>(".nav-btn[data-page]").forEach((btn) => {
      btn.addEventListener("click", () => this.switchPage(btn.dataset.page as PageId));
    });
    $("btn-toggle-theme").addEventListener("click", () => {
      this.dark = !this.dark;
      document.documentElement.dataset.theme = this.dark ? "dark" : "light";
      this.backdrop.setDark(this.dark);
      $("theme-tag").textContent = this.dark ? "Obsidian 深空" : "Soft Slate 冷灰";
      this.scope.draw();
      this.toast("主题已切换", `当前外观：${this.dark ? "Obsidian 深空黑曜" : "Soft Slate 柔雾冷灰"}`);
    });

    // 本地安装与在线更新弹窗
    const refreshInstallStatus = async () => {
      try {
        const st = await api.getInstallStatus();
        const modeTxt = st.is_installed_copy ? "当前运行：已本地安装版" : "当前运行：绿色便携版（与本地安装并存）";
        const existTxt = st.local_install_exists ? "已存在本地安装副本" : "尚未本地安装";
        $("install-status-box").innerHTML =
          `<b>${modeTxt}</b>（平台：${escapeHtml(st.platform)} · v${escapeHtml(st.version)}）<br/>` +
          `<span class="muted-cap">当前路径：</span><span class="mono">${escapeHtml(st.current_exe)}</span><br/>` +
          `<span class="muted-cap">安装目录：</span><span class="mono">${escapeHtml(st.install_path)}</span>（${existTxt}）`;
        ($("btn-do-uninstall") as HTMLButtonElement).disabled = !st.local_install_exists || st.is_installed_copy;
      } catch (err) {
        $("install-status-box").textContent = `读取状态失败：${String(err)}`;
      }
    };
    $("btn-open-install").addEventListener("click", () => {
      $("modal-install").classList.add("open");
      void refreshInstallStatus();
    });
    $("install-close").addEventListener("click", () => $("modal-install").classList.remove("open"));
    $("btn-do-install").addEventListener("click", async () => {
      try {
        const desk = ($("install-desktop-chk") as HTMLInputElement).checked;
        const msg = await api.installLocally(desk);
        this.toast("本地安装完成", msg, "success");
        await refreshInstallStatus();
      } catch (err) {
        this.toast("安装失败", String(err), "error");
      }
    });
    $("btn-do-uninstall").addEventListener("click", async () => {
      try {
        const msg = await api.uninstallLocally();
        this.toast("卸载完成", msg, "info");
        await refreshInstallStatus();
      } catch (err) {
        this.toast("卸载失败", String(err), "warning");
      }
    });
    $("btn-check-update").addEventListener("click", async () => {
      $("update-info-box").textContent = "正在连接 GitHub Releases 检查最新版本...";
      $("btn-apply-update").style.display = "none";
      this.pendingUpdateUrl = null;
      try {
        const res = await api.checkForUpdates();
        if (res.has_update && res.download_url) {
          this.pendingUpdateUrl = res.download_url;
          $("update-info-box").innerHTML =
            `<b style="color:var(--success)">发现新版本 v${escapeHtml(res.latest_version)}</b>（当前 v${escapeHtml(res.current_version)}）<br/>` +
            `匹配资产：<span class="mono">${escapeHtml(res.asset_name ?? "")}</span>`;
          $("btn-apply-update").style.display = "inline-flex";
        } else if (res.has_update) {
          $("update-info-box").innerHTML = `发现新版本 <b>v${escapeHtml(res.latest_version)}</b>，但暂未匹配到当前平台的直链资产。`;
        } else {
          $("update-info-box").innerHTML = `当前已是最新版本 <b>v${escapeHtml(res.current_version)}</b>（远端最新 v${escapeHtml(res.latest_version)}）。`;
        }
      } catch (err) {
        $("update-info-box").textContent = String(err);
      }
    });
    $("btn-apply-update").addEventListener("click", async () => {
      if (!this.pendingUpdateUrl) return;
      $("btn-apply-update").textContent = "正在下载更新...";
      try {
        const msg = await api.downloadAndApplyUpdate(this.pendingUpdateUrl);
        this.toast("更新完成", msg, "success");
      } catch (err) {
        $("btn-apply-update").textContent = "⚡ 立即下载并更新重启";
        this.toast("更新失败", String(err), "error");
      }
    });

    // 顶栏单位、光效、安全滑块、急停与侧栏折叠
    document.querySelectorAll<HTMLButtonElement>("#unit-segment .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        this.useDegRpm = b.dataset.val === "deg";
        document.querySelectorAll<HTMLButtonElement>("#unit-segment .seg-btn").forEach((x) => {
          x.classList.toggle("active", x === b);
        });
        this.scope.setUnitMode(this.useDegRpm);
        $("pos-target-lbl").textContent = this.useDegRpm ? "目标角度 (°)" : "目标位置 (rad)";
        $("pos-vlim-lbl").textContent = this.useDegRpm ? "限速 (RPM)" : "限速 (rad/s)";
        $("vel-target-lbl").textContent = this.useDegRpm ? "目标转速 (RPM)" : "目标速度 (rad/s)";
      });
    });

    document.querySelectorAll<HTMLButtonElement>("#fx-segment .seg-btn").forEach((b) => {
      b.addEventListener("click", () => {
        const full = b.dataset.val === "full";
        document.querySelectorAll<HTMLButtonElement>("#fx-segment .seg-btn").forEach((x) => {
          x.classList.toggle("active", x === b);
        });
        this.backdrop.setFullFx(full);
        this.toast("光效档位", full ? "已开启极光字符波纹与动态光效" : "已切换静默省电模式");
      });
    });

    $("safety-slider").addEventListener("input", () => {
      const val = Number(($("safety-slider") as HTMLInputElement).value);
      const badge = $("safety-badge");
      badge.className = "safety-badge mono";
      if (val <= 40) {
        badge.textContent = `${val}% 保护`;
      } else if (val <= 75) {
        badge.textContent = `${val}% 常规`;
        badge.classList.add("warn");
      } else {
        badge.textContent = `${val}% 高出力`;
        badge.classList.add("danger");
      }
      void api.setSafetyScale(val / 100);
    });

    const triggerEstop = async () => {
      this.stopRawCanLoop();
      await api.emergencyStopAll();
      $("status-lbl").textContent = "急停已触发：已停止全部定时下发并向所有电机发送失能指令。";
      this.toast("急停已触发", "已停止所有下发并向全部电机发送失能指令", "warning");
    };
    $("btn-estop").addEventListener("click", () => void triggerEstop());
    $("btn-all-off").addEventListener("click", () => void triggerEstop());
    $("btn-disable-all").addEventListener("click", () => void triggerEstop());

    window.addEventListener("keydown", (e) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if (e.code === "Space" && !typing) {
        e.preventDefault();
        void triggerEstop();
        return;
      }
      if (e.ctrlKey && !e.altKey && !e.shiftKey) {
        const pageMap: Record<string, PageId> = {
          Digit1: "debug",
          Digit2: "fleet",
          Digit3: "params",
          Digit4: "can",
          Digit5: "guide",
        };
        if (pageMap[e.code]) {
          e.preventDefault();
          this.switchPage(pageMap[e.code]);
          return;
        }
      }
      if (!typing && !e.ctrlKey && !e.altKey && this.activePage === "debug") {
        if (e.code === "KeyP") {
          $("btn-scope-pause").click();
        } else if (e.code === "KeyF") {
          this.scope.resetAxes();
        }
      }
    });

    $("btn-toggle-side").addEventListener("click", () => {
      $("right-sidebar").classList.toggle("collapsed");
    });

    // 右侧连接与串口
    const syncAdapterUi = () => {
      const kind = ($("adapter-select") as HTMLSelectElement).value as AdapterKind;
      const needPort = kind === "damiao_usb2can" || kind === "slcan";
      ($("port-select") as HTMLSelectElement).disabled = !needPort;
      ($("btn-refresh-ports") as HTMLButtonElement).disabled = !needPort;
      ($("baud-select") as HTMLSelectElement).disabled = kind === "simulator";
    };
    $("adapter-select").addEventListener("change", syncAdapterUi);
    syncAdapterUi();

    $("btn-refresh-ports").addEventListener("click", async () => {
      const ports = await api.listPorts();
      this.populatePorts(ports);
    });

    $("btn-connect").addEventListener("click", async () => {
      if (this.snapshot?.connected) {
        this.stopRawCanLoop();
        await api.disconnectDevice();
        $("btn-connect").textContent = "▶ 连接设备";
        $("btn-connect").className = "pill-btn primary";
        $("conn-badge").textContent = "未连接";
        $("conn-dot").className = "pulse-dot";
        $("status-lbl").textContent = "已断开连接，所有电机已安全失能。";
        this.toast("已断开连接", "全部电机已安全失能");
        return;
      }
      const kind = ($("adapter-select") as HTMLSelectElement).value as AdapterKind;
      const port = ($("port-select") as HTMLSelectElement).value;
      const canBaud = Number(($("baud-select") as HTMLSelectElement).value);
      const serBaud = kind === "damiao_usb2can" ? 921600 : 115200;
      try {
        const label = await api.connectDevice(kind, port, canBaud, serBaud);
        $("btn-connect").textContent = "✕ 断开连接";
        $("btn-connect").className = "pill-btn muted";
        $("conn-badge").textContent = label;
        $("conn-dot").className = "pulse-dot active";
        $("status-lbl").textContent = `已连接 ${label} — 按键盘空格键随时触发全局急停。`;
        this.toast("连接成功", `当前后端：${label}`, "success");
      } catch (err) {
        this.toast("连接失败", String(err), "error");
      }
    });

    // 扫描 / 添加 / 移除电机
    $("btn-scan").addEventListener("click", async () => {
      try {
        const added = await api.scanBus();
        if (added.length > 0) {
          this.toast("总线扫描完成", `新发现 ${added.length} 台电机：${added.map((c) => c.name).join("、")}`, "success");
        } else {
          this.toast("总线扫描完成", "未发现新的未注册电机");
        }
      } catch (err) {
        this.toast("扫描失败", String(err), "warning");
      }
    });

    $("btn-add-motor").addEventListener("click", () => {
      this.syncAddModalPreset();
      $("modal-add").classList.add("open");
    });
    $("add-preset").addEventListener("change", () => this.syncAddModalPreset());
    $("add-tx").addEventListener("input", () => {
      if (!this.bootstrap) return;
      const p = this.bootstrap.presets.find((x) => x.key === ($("add-preset") as HTMLSelectElement).value);
      const tx = Number.parseInt(($("add-tx") as HTMLInputElement).value.trim(), 0);
      if (p && Number.isFinite(tx) && tx >= 0) {
        ($("add-rx") as HTMLInputElement).value = `0x${calcDefaultRx(p, tx).toString(16).toUpperCase()}`;
      }
    });
    $("add-cancel").addEventListener("click", () => $("modal-add").classList.remove("open"));
    $("add-confirm").addEventListener("click", async () => {
      const key = ($("add-preset") as HTMLSelectElement).value;
      const name = ($("add-name") as HTMLInputElement).value.trim();
      const tx = Number.parseInt(($("add-tx") as HTMLInputElement).value.trim(), 0);
      const rx = Number.parseInt(($("add-rx") as HTMLInputElement).value.trim(), 0);
      const reverse = ($("add-reverse") as HTMLInputElement).checked;
      const safeTau = Number(($("add-safe-tau") as HTMLInputElement).value);
      if (!Number.isFinite(tx) || !Number.isFinite(rx)) {
        this.toast("格式错误", "请填写合法的十进制或 0x 十六进制 CAN ID", "error");
        return;
      }
      try {
        const cfg = await api.addMotorFromPreset(key, name, tx, rx, reverse, safeTau);
        this.selectedUid = cfg.uid;
        $("modal-add").classList.remove("open");
        this.toast("已添加电机", `${cfg.name} (发送 0x${cfg.tx_id.toString(16).toUpperCase()} / 反馈 0x${cfg.rx_id.toString(16).toUpperCase()})`, "success");
      } catch (err) {
        this.toast("添加失败", String(err), "error");
      }
    });

    $("btn-remove-motor").addEventListener("click", async () => {
      const m = this.selectedMotor();
      if (!m) return;
      await api.removeMotor(m.config.uid);
      this.selectedUid = null;
      this.toast("已移除电机", m.config.name);
    });

    // 台架配置 JSON 导出 / 导入
    $("btn-export-rig").addEventListener("click", async () => {
      const configs = await api.exportMotorsConfig();
      if (configs.length === 0) {
        this.toast("暂无电机", "请先添加或扫描电机后再导出台架配置", "warning");
        return;
      }
      const blob = new Blob([JSON.stringify(configs, null, 2)], { type: "application/json;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "rm_motor_rig.json";
      a.click();
      URL.revokeObjectURL(url);
      this.toast("台架已导出", `已保存 ${configs.length} 台电机配置至 rm_motor_rig.json`, "success");
    });
    $("btn-import-rig").addEventListener("click", () => {
      ($("rig-file-input") as HTMLInputElement).click();
    });
    $("rig-file-input").addEventListener("change", async () => {
      const input = $("rig-file-input") as HTMLInputElement;
      const file = input.files?.[0];
      input.value = "";
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text()) as MotorConfig[];
        if (!Array.isArray(parsed)) throw new Error("JSON 根节点必须是电机配置数组");
        const count = await api.importMotorsConfig(parsed);
        this.toast("台架已导入", `成功载入 ${count} 台电机配置`, "success");
      } catch (err) {
        this.toast("导入失败", String(err), "error");
      }
    });

    // 示波器工具条
    const bindScopePill = (id: string, ch: "pos" | "vel" | "tau" | "target") => {
      const el = $(id);
      el.addEventListener("click", () => {
        const on = el.classList.toggle("active");
        this.scope.setChannelVisible(ch, on);
      });
    };
    bindScopePill("pill-pos", "pos");
    bindScopePill("pill-vel", "vel");
    bindScopePill("pill-tau", "tau");
    bindScopePill("pill-target", "target");
    $("btn-scope-pause").addEventListener("click", () => {
      this.scopePaused = !this.scopePaused;
      this.scope.setPaused(this.scopePaused);
      $("btn-scope-pause").classList.toggle("active", this.scopePaused);
      $("btn-scope-pause").textContent = this.scopePaused ? "▶" : "⏸";
    });
    $("btn-scope-fit").addEventListener("click", () => {
      document.querySelectorAll<HTMLButtonElement>(".scope-win").forEach((b) => {
        b.classList.toggle("active", b.dataset.span === "all");
      });
      this.scope.resetAxes();
    });
    document.querySelectorAll<HTMLButtonElement>(".scope-win").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll<HTMLButtonElement>(".scope-win").forEach((b) => b.classList.toggle("active", b === btn));
        const sp = btn.dataset.span;
        this.scope.setTimeWindow(sp === "all" ? null : Number(sp));
      });
    });
    $("btn-scope-csv").addEventListener("click", () => {
      const name = this.selectedMotor()?.config.name ?? "motor";
      if (this.scope.exportCsv(name)) {
        this.toast("导出成功", `已导出 ${name} 波形 CSV`, "success");
      } else {
        this.toast("暂无数据", "当前示波器还没有可导出的波形采样", "warning");
      }
    });
    $("btn-scope-clear").addEventListener("click", () => void api.clearHistory(this.selectedUid));

    // 单机快捷控制与标零向导
    $("btn-enable").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      await api.enableMotor(m.config.uid);
      this.toast("已使能", `${m.config.name} 进入使能运行态`, "success");
    });
    $("btn-disable").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      await api.disableMotor(m.config.uid);
      this.toast("已失能", `${m.config.name} 已进入放松状态`);
    });
    $("btn-clear-err").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      await api.clearError(m.config.uid);
      this.toast("清除故障", `已向 ${m.config.name} 发送清错指令`);
    });
    $("btn-zero").addEventListener("click", () => {
      const m = this.requireSelected();
      if (!m) return;
      const hwOk = ["DM", "RobStride", "CyberGear", "HT04"].includes(m.config.brand);
      $("zero-title").textContent = `安全标定零点 · ${m.config.name}`;
      $("zero-cur-deg").textContent = `${(m.state.pos_rad * RAD_TO_DEG >= 0 ? "+" : "")}${(m.state.pos_rad * RAD_TO_DEG).toFixed(2)}°`;
      const rbHw = $("zero-hw") as HTMLInputElement;
      const rbSw = $("zero-sw") as HTMLInputElement;
      rbHw.disabled = !hwOk;
      rbHw.checked = hwOk;
      rbSw.checked = !hwOk;
      $("modal-zero").classList.add("open");
    });
    $("zero-cancel").addEventListener("click", () => $("modal-zero").classList.remove("open"));
    $("zero-confirm").addEventListener("click", async () => {
      const m = this.requireSelected();
      $("modal-zero").classList.remove("open");
      if (!m) return;
      const hw = ($("zero-hw") as HTMLInputElement).checked && !($("zero-hw") as HTMLInputElement).disabled;
      const res = await api.zeroMotor(m.config.uid, hw);
      this.toast(res.ok ? "标零完成" : "标零失败", `${m.config.name}：${res.message}`, res.ok ? "success" : "error");
    });

    $("btn-go-home").addEventListener("click", () => this.quickMoveDeg(0));
    $("btn-jog-neg").addEventListener("click", () => this.jog(-1));
    $("btn-jog-pos").addEventListener("click", () => this.jog(1));

    // 模式切换与滑块联动
    document.querySelectorAll<HTMLButtonElement>("#mode-segment .seg-btn").forEach((b) => {
      b.addEventListener("click", () => this.switchMode(b.dataset.mode as ModeTab));
    });

    $("pos-slider").addEventListener("input", () => {
      if (this.syncingSlider) return;
      this.syncingSlider = true;
      const deg = Number(($("pos-slider") as HTMLInputElement).value) / 10;
      ($("pos-spin") as HTMLInputElement).value = (this.useDegRpm ? deg : deg * DEG_TO_RAD).toFixed(2);
      this.syncingSlider = false;
      if (($("stream-switch") as HTMLInputElement).checked && this.snapshot?.connected && this.selectedUid) {
        void this.applyCurrentCommand(true);
      }
    });
    $("pos-spin").addEventListener("input", () => {
      if (this.syncingSlider) return;
      this.syncingSlider = true;
      const v = Number(($("pos-spin") as HTMLInputElement).value);
      const deg = this.useDegRpm ? v : v * RAD_TO_DEG;
      ($("pos-slider") as HTMLInputElement).value = String(Math.max(-1800, Math.min(1800, Math.round(deg * 10))));
      this.syncingSlider = false;
    });
    document.querySelectorAll<HTMLButtonElement>(".quick-deg").forEach((b) => {
      b.addEventListener("click", () => this.quickMoveDeg(Number(b.dataset.deg)));
    });

    $("vel-slider").addEventListener("input", () => {
      if (this.syncingSlider) return;
      this.syncingSlider = true;
      const rpm = Number(($("vel-slider") as HTMLInputElement).value) / 10;
      ($("vel-spin") as HTMLInputElement).value = (this.useDegRpm ? rpm : rpm * RPM_TO_RAD_S).toFixed(2);
      this.syncingSlider = false;
      if (($("stream-switch") as HTMLInputElement).checked && this.snapshot?.connected && this.selectedUid) {
        void this.applyCurrentCommand(true);
      }
    });
    $("vel-spin").addEventListener("input", () => {
      if (this.syncingSlider) return;
      this.syncingSlider = true;
      const v = Number(($("vel-spin") as HTMLInputElement).value);
      const rpm = this.useDegRpm ? v : v * RAD_S_TO_RPM;
      ($("vel-slider") as HTMLInputElement).value = String(Math.max(-1000, Math.min(1000, Math.round(rpm * 10))));
      this.syncingSlider = false;
    });
    document.querySelectorAll<HTMLButtonElement>(".quick-rpm").forEach((b) => {
      b.addEventListener("click", () => {
        const rpm = Number(b.dataset.rpm);
        this.switchMode("vel");
        ($("vel-spin") as HTMLInputElement).value = (this.useDegRpm ? rpm : rpm * RPM_TO_RAD_S).toFixed(2);
        ($("vel-slider") as HTMLInputElement).value = String(Math.round(rpm * 10));
        void this.applyCurrentCommand(false);
      });
    });

    $("btn-tau-zero").addEventListener("click", () => {
      ($("tau-spin") as HTMLInputElement).value = "0";
      void this.applyCurrentCommand(false);
    });
    document.querySelectorAll<HTMLButtonElement>(".mit-preset").forEach((b) => {
      b.addEventListener("click", () => {
        ($("mit-kp") as HTMLInputElement).value = b.dataset.kp ?? "12";
        ($("mit-kd") as HTMLInputElement).value = b.dataset.kd ?? "1";
      });
    });

    // 信号发生器启停
    $("btn-wave-toggle").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      const nextOn = !m.wave_gen.enabled;
      const mode = ($("wave-mode") as HTMLSelectElement).value as ControlMode;
      const rawAmp = Number(($("wave-amp") as HTMLInputElement).value);
      const rawOff = Number(($("wave-off") as HTMLInputElement).value);
      const toSi = (v: number) => {
        if (!this.useDegRpm) return v;
        if (mode === "position") return v * DEG_TO_RAD;
        if (mode === "velocity") return v * RPM_TO_RAD_S;
        return v;
      };
      await api.setWaveGen(m.config.uid, {
        enabled: nextOn,
        shape: ($("wave-shape") as HTMLSelectElement).value as WaveShape,
        mode,
        amplitude: toSi(rawAmp),
        offset: toSi(rawOff),
        freq_hz: Number(($("wave-freq") as HTMLInputElement).value),
      });
      this.toast(
        nextOn ? "信号发生器已启动" : "信号发生器已停止",
        `${m.config.name} · ${mode} ${($("wave-shape") as HTMLSelectElement).value}`,
        nextOn ? "success" : "info",
      );
    });

    $("rate-spin").addEventListener("change", () => {
      void api.setTxRateHz(Number(($("rate-spin") as HTMLInputElement).value));
    });
    $("btn-stop-stream").addEventListener("click", async () => {
      const m = this.selectedMotor();
      if (!m) return;
      await api.stopStreaming(m.config.uid);
      this.toast("已停止定时发送", m.config.name);
    });
    $("btn-send-cmd").addEventListener("click", () => void this.applyCurrentCommand(false));

    // 多机总控
    $("btn-enable-all").addEventListener("click", async () => {
      if (!this.snapshot?.connected) {
        this.toast("未连接设备", "请先在右侧连接设备", "warning");
        return;
      }
      await api.enableAll();
      this.toast("全部使能", "已向列表中所有电机发送使能指令", "success");
    });
    $("btn-soft-zero-all").addEventListener("click", async () => {
      await api.softZeroAll();
      this.toast("批量软件归零", "列表中全部电机位置已软件归零", "success");
    });

    // 参数配置页
    $("btn-read-params").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      this.rebuildParamTable(true);
      const ok = await api.readAllParams(m.config.uid);
      if (!ok) {
        this.toast("不支持", "当前电机型号不支持 CAN 寄存器读写", "warning");
        return;
      }
      this.toast("正在读取参数", `已向 ${m.config.name} 发送寄存器查询`);
    });
    $("btn-write-params").addEventListener("click", async () => {
      const m = this.requireSelected();
      if (!m) return;
      const specs = this.currentParamSpecs(m);
      const entries: ParamWriteEntry[] = [];
      for (const s of specs) {
        if (!s.writable) continue;
        const inp = document.querySelector<HTMLInputElement>(`input[data-param-addr="${s.address}"]`);
        if (!inp) continue;
        const text = inp.value.trim();
        if (!text || text === "--") continue;
        const val = s.value_type === "float" ? Number.parseFloat(text) : Number.parseInt(text, 0);
        if (!Number.isFinite(val)) {
          this.toast("数值格式错误", `${s.label} 的值 "${text}" 无效`, "error");
          return;
        }
        const old = m.params[s.address];
        if (old === undefined || Math.abs(old - val) > 1e-5) {
          entries.push({ address: s.address, value: val, value_type: s.value_type });
        }
      }
      try {
        const written = await api.writeParamsBatch(m.config.uid, entries);
        this.toast("参数已写入", `共更新 ${written} 项（掉电保存请点击【存入 Flash】）`, "success");
      } catch (err) {
        this.toast("写入失败", String(err), "error");
      }
    });
    $("btn-save-flash").addEventListener("click", () => {
      const m = this.requireSelected();
      if (!m) return;
      $("flash-desc").textContent = `将先自动失能【${m.config.name}】，再把全部参数永久写入电机内部 Flash，是否继续？`;
      $("modal-flash").classList.add("open");
    });
    $("flash-cancel").addEventListener("click", () => $("modal-flash").classList.remove("open"));
    $("flash-confirm").addEventListener("click", async () => {
      const m = this.requireSelected();
      $("modal-flash").classList.remove("open");
      if (!m) return;
      const res = await api.saveParamsToFlash(m.config.uid);
      this.toast(res.ok ? "Flash 写入已发送" : "保存失败", res.message, res.ok ? "success" : "error");
    });

    // CAN 分析页
    $("btn-can-pause").addEventListener("click", () => {
      this.canPaused = !this.canPaused;
      $("btn-can-pause").classList.toggle("active", this.canPaused);
      $("btn-can-pause").textContent = this.canPaused ? "▶ 继续滚动" : "⏸ 暂停滚动";
    });
    $("btn-can-clear").addEventListener("click", () => void api.clearFrameLog());
    $("btn-can-csv").addEventListener("click", () => {
      const frames = this.snapshot?.can_frames ?? [];
      if (frames.length === 0) {
        this.toast("暂无报文", "当前 CAN 缓冲区为空", "warning");
        return;
      }
      const lines = ["timestamp,direction,can_id,type,data_hex,note"];
      for (const f of frames) {
        const idStr = f.is_ext
          ? `0x${f.can_id.toString(16).toUpperCase().padStart(8, "0")}`
          : `0x${f.can_id.toString(16).toUpperCase().padStart(3, "0")}`;
        const hex = f.data.map((b) => b.toString(16).toUpperCase().padStart(2, "0")).join(" ");
        lines.push(`${f.timestamp.toFixed(4)},${f.direction},${idStr},${f.is_ext ? "EXT" : "STD"},"${hex}","${f.note.replaceAll('"', '""')}"`);
      }
      const blob = new Blob([`${lines.join("\n")}\n`], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "can_log.csv";
      a.click();
      URL.revokeObjectURL(url);
      this.toast("导出成功", `已导出 ${frames.length} 帧 CAN 报文至 can_log.csv`, "success");
    });
    document.querySelectorAll<HTMLButtonElement>(".can-tpl").forEach((b) => {
      b.addEventListener("click", () => {
        ($("raw-tx-id") as HTMLInputElement).value = b.dataset.id ?? "0x01";
        ($("raw-tx-ext") as HTMLInputElement).checked = b.dataset.ext === "1";
        ($("raw-tx-data") as HTMLInputElement).value = b.dataset.hex ?? "";
      });
    });
    const sendRawFromInputs = async (): Promise<boolean> => {
      const idText = ($("raw-tx-id") as HTMLInputElement).value.trim();
      const hexText = ($("raw-tx-data") as HTMLInputElement).value.trim().replaceAll(/\s+/g, "");
      const isExt = ($("raw-tx-ext") as HTMLInputElement).checked;
      const canId = Number.parseInt(idText, 0);
      if (!Number.isFinite(canId) || hexText.length % 2 !== 0) {
        this.toast("报文格式错误", "请检查 CAN ID 与 HEX 数据格式", "error");
        return false;
      }
      const data: number[] = [];
      for (let i = 0; i < hexText.length; i += 2) {
        const b = Number.parseInt(hexText.slice(i, i + 2), 16);
        if (!Number.isFinite(b)) {
          this.toast("报文格式错误", "HEX 字节解析失败", "error");
          return false;
        }
        data.push(b);
      }
      try {
        await api.sendRawCan(canId, data, isExt);
        return true;
      } catch (err) {
        this.toast("发送失败", String(err), "warning");
        return false;
      }
    };
    $("btn-raw-send").addEventListener("click", () => void sendRawFromInputs());
    $("btn-raw-loop").addEventListener("click", async () => {
      if (this.rawLoopTimer !== null) {
        this.stopRawCanLoop();
        return;
      }
      const periodMs = Math.max(10, Math.min(10000, Number(($("raw-tx-period") as HTMLInputElement).value) || 100));
      const ok = await sendRawFromInputs();
      if (!ok) return;
      this.rawLoopCount = 1;
      const btn = $("btn-raw-loop");
      btn.className = "pill-btn sm danger";
      btn.textContent = `⏹ 停止 (${this.rawLoopCount})`;
      this.rawLoopTimer = window.setInterval(async () => {
        if (!this.snapshot?.connected) {
          this.stopRawCanLoop();
          return;
        }
        const sent = await sendRawFromInputs();
        if (!sent) {
          this.stopRawCanLoop();
          return;
        }
        this.rawLoopCount += 1;
        btn.textContent = `⏹ 停止 (${this.rawLoopCount})`;
      }, periodMs);
    });
    for (const id of ["raw-tx-id", "raw-tx-data"]) {
      $(id).addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          void sendRawFromInputs();
        }
      });
    }
  }

  private quickMoveDeg(deg: number): void {
    this.switchMode("pos");
    ($("pos-spin") as HTMLInputElement).value = (this.useDegRpm ? deg : deg * DEG_TO_RAD).toFixed(2);
    ($("pos-slider") as HTMLInputElement).value = String(Math.max(-1800, Math.min(1800, Math.round(deg * 10))));
    void this.applyCurrentCommand(false);
  }

  private jog(dir: number): void {
    const m = this.requireSelected();
    if (!m) return;
    const stepDeg = Number(($("jog-step") as HTMLInputElement).value) * dir;
    const targetRad = m.state.pos_rad + stepDeg * DEG_TO_RAD;
    this.switchMode("pos");
    ($("pos-spin") as HTMLInputElement).value = (this.useDegRpm ? targetRad * RAD_TO_DEG : targetRad).toFixed(2);
    void this.applyCurrentCommand(true);
  }

  private async applyCurrentCommand(silent: boolean): Promise<void> {
    const m = silent ? this.selectedMotor() : this.requireSelected();
    if (!m || !this.snapshot?.connected) return;
    const cmd: ControlCommand = {
      mode: "idle",
      target_pos_rad: 0,
      target_vel_rad_s: 0,
      target_torque_nm: 0,
      kp: 10,
      kd: 1,
      vel_limit_rad_s: 3,
      torque_limit_nm: 3,
      current_limit_ratio: 0.3,
    };
    if (this.activeMode === "pos") {
      const pVal = Number(($("pos-spin") as HTMLInputElement).value);
      const vLim = Number(($("pos-vlim-spin") as HTMLInputElement).value);
      cmd.mode = "position";
      cmd.target_pos_rad = this.useDegRpm ? pVal * DEG_TO_RAD : pVal;
      cmd.vel_limit_rad_s = this.useDegRpm ? vLim * RPM_TO_RAD_S : vLim;
      cmd.kp = 20;
      cmd.kd = 1.5;
    } else if (this.activeMode === "vel") {
      const vVal = Number(($("vel-spin") as HTMLInputElement).value);
      cmd.mode = "velocity";
      cmd.target_vel_rad_s = this.useDegRpm ? vVal * RPM_TO_RAD_S : vVal;
      cmd.kd = 1.8;
    } else if (this.activeMode === "torque") {
      cmd.mode = "torque";
      cmd.target_torque_nm = Number(($("tau-spin") as HTMLInputElement).value);
    } else {
      cmd.mode = ($("pvt-switch") as HTMLInputElement).checked ? "pvt" : "mit";
      cmd.target_pos_rad = Number(($("mit-p") as HTMLInputElement).value);
      cmd.target_vel_rad_s = Number(($("mit-v") as HTMLInputElement).value);
      cmd.kp = Number(($("mit-kp") as HTMLInputElement).value);
      cmd.kd = Number(($("mit-kd") as HTMLInputElement).value);
      cmd.target_torque_nm = Number(($("mit-tff") as HTMLInputElement).value);
      cmd.vel_limit_rad_s = Math.max(0.5, Math.abs(cmd.target_vel_rad_s) || 3.0);
    }
    const streaming = ($("stream-switch") as HTMLInputElement).checked;
    await api.setCommand(m.config.uid, cmd, streaming, true);
    $("status-lbl").textContent = `已向 ${m.config.name} 下发 ${cmd.mode} 目标。`;
  }

  private async pollSnapshot(): Promise<void> {
    if (this.polling) return;
    this.polling = true;
    try {
      const includeCan = this.activePage === "can" && !this.canPaused;
      const filter = ($("can-filter") as HTMLInputElement).value;
      const snap = await api.getSnapshot(this.selectedUid, filter, includeCan);
      this.snapshot = snap;
      if (!this.selectedUid && snap.motors.length > 0) {
        this.selectedUid = snap.motors[0].config.uid;
      } else if (this.selectedUid && !snap.motors.some((m) => m.config.uid === this.selectedUid)) {
        this.selectedUid = snap.motors[0]?.config.uid ?? null;
      }
      this.renderSnapshot(snap);
    } finally {
      this.polling = false;
    }
  }

  private stopRawCanLoop(): void {
    if (this.rawLoopTimer !== null) {
      window.clearInterval(this.rawLoopTimer);
      this.rawLoopTimer = null;
    }
    const btn = document.getElementById("btn-raw-loop");
    if (btn) {
      btn.className = "pill-btn sm";
      btn.textContent = "↻ 循环发送";
    }
  }

  private renderSnapshot(snap: UiSnapshot): void {
    this.uiTick += 1;
    // 检测硬件热拔出或意外掉线，自动同步顶栏与连接按钮状态
    if (this.lastConnected && !snap.connected) {
      this.stopRawCanLoop();
      $("btn-connect").textContent = "▶ 连接设备";
      $("btn-connect").className = "pill-btn primary";
      $("conn-badge").textContent = "未连接";
      $("conn-dot").className = "pulse-dot";
      $("status-lbl").textContent = "设备连接已断开，请检查 USB-CAN 接线后重新连接。";
    }
    this.lastConnected = snap.connected;

    const sel = this.selectedMotor();

    // 实时转子微标 + 示波器（30Hz）
    const rotorDeg = sel ? sel.state.pos_rad * RAD_TO_DEG : (this.idleRotorDeg = (this.idleRotorDeg + 0.6) % 360);
    $("rotor-group").setAttribute("transform", `rotate(${rotorDeg.toFixed(1)} 32 32)`);
    if (this.activePage === "debug") {
      this.scope.updateData(snap.selected_scope);
    }

    $("stats-lbl").textContent = `${this.backdrop.measuredFps()} FPS  |  TX ${snap.tx_count} · RX ${snap.rx_count}`;
    this.renderMotorCards(snap.motors);

    if (sel) {
      const st = sel.state;
      if (this.useDegRpm) {
        $("tele-pos-val").textContent = `${st.pos_rad >= 0 ? "+" : ""}${(st.pos_rad * RAD_TO_DEG).toFixed(2)}`;
        $("tele-pos-unit").textContent = "°";
        $("tele-pos-sub").textContent = `${st.pos_rad >= 0 ? "+" : ""}${st.pos_rad.toFixed(3)} rad`;
        $("tele-vel-val").textContent = `${st.vel_rad_s >= 0 ? "+" : ""}${(st.vel_rad_s * RAD_S_TO_RPM).toFixed(1)}`;
        $("tele-vel-unit").textContent = "RPM";
        $("tele-vel-sub").textContent = `${st.vel_rad_s >= 0 ? "+" : ""}${st.vel_rad_s.toFixed(2)} rad/s`;
      } else {
        $("tele-pos-val").textContent = `${st.pos_rad >= 0 ? "+" : ""}${st.pos_rad.toFixed(3)}`;
        $("tele-pos-unit").textContent = "rad";
        $("tele-pos-sub").textContent = `${st.pos_rad >= 0 ? "+" : ""}${(st.pos_rad * RAD_TO_DEG).toFixed(1)}°`;
        $("tele-vel-val").textContent = `${st.vel_rad_s >= 0 ? "+" : ""}${st.vel_rad_s.toFixed(2)}`;
        $("tele-vel-unit").textContent = "rad/s";
        $("tele-vel-sub").textContent = `${st.vel_rad_s >= 0 ? "+" : ""}${(st.vel_rad_s * RAD_S_TO_RPM).toFixed(1)} RPM`;
      }
      $("tele-tau-val").textContent = `${st.torque_nm >= 0 ? "+" : ""}${st.torque_nm.toFixed(2)}`;
      const isCurBrand = sel.config.brand === "DJI" || sel.config.brand === "LK" || sel.config.brand === "BM";
      $("tele-tau-sub").textContent = isCurBrand
        ? `电流 ${st.current_a >= 0 ? "+" : ""}${st.current_a.toFixed(2)} A`
        : `已收 ${st.rx_count} 帧`;
      $("tele-temp-val").textContent = `${Math.round(st.mos_temp_c)} / ${Math.round(st.rotor_temp_c)}`;
      $("tele-temp-sub").textContent = st.vbus_v > 0 ? `母线 ${st.vbus_v.toFixed(1)} V` : "MOS / 线圈";
      $("tele-temp-card").style.setProperty("--accent", Math.max(st.mos_temp_c, st.rotor_temp_c) >= 70 ? "#E5534B" : "#9B72CB");
      $("tele-state-val").textContent = st.state_text;
      $("tele-state-unit").textContent = st.online ? "在线" : "离线";
      $("tele-state-sub").textContent = st.fault_text;
      $("tele-state-card").style.setProperty("--accent", st.has_fault ? "#E5534B" : st.enabled ? "#4CC39A" : "#669DF6");

      if (this.activePage === "params") {
        this.rebuildParamTable(false);
        this.syncParamValues(sel);
      }
      const waveBtn = $("btn-wave-toggle");
      waveBtn.textContent = sel.wave_gen.enabled ? "⏹ 停止波形" : "▶ 启动波形";
      waveBtn.className = sel.wave_gen.enabled ? "pill-btn sm danger" : "pill-btn sm primary";
    }

    // 表格页按 15Hz 节流渲染
    if (this.uiTick % 2 !== 0) return;

    if (this.activePage === "fleet") {
      this.renderFleetTable(snap.motors);
    } else if (this.activePage === "can" && !this.canPaused) {
      this.renderCanTable(snap.can_frames);
    }
  }

  private renderMotorCards(motors: MotorSummary[]): void {
    $("motor-count").textContent = `${motors.length} 台`;
    const host = $("motor-list");
    if (motors.length === 0) {
      if (this.renderedMotorKey !== "__empty__") {
        this.renderedMotorKey = "__empty__";
        host.innerHTML = `<div class="muted-cap" style="text-align:center;padding:24px 8px">暂无电机<br/>连接后点击【一键扫描】或【添加】</div>`;
      }
      return;
    }

    const key = motors.map((m) => m.config.uid).join("|");
    if (this.renderedMotorKey !== key) {
      this.renderedMotorKey = key;
      host.innerHTML = motors
        .map(
          (m) => `
          <div class="motor-card" data-uid="${escapeHtml(m.config.uid)}">
            <div class="motor-card-row">
              <div class="field-row"><span class="pulse-dot" data-role="dot"></span><strong data-role="name">${escapeHtml(m.config.name)}</strong></div>
              <span class="brand-badge" data-role="badge">${m.config.brand}</span>
            </div>
            <div class="motor-card-row">
              <span class="muted-cap" data-role="meta"></span>
              <span class="mono" data-role="pos" style="color:var(--primary-glow);font-weight:700"></span>
            </div>
          </div>`,
        )
        .join("");
      host.querySelectorAll<HTMLElement>(".motor-card").forEach((card) => {
        card.addEventListener("click", () => {
          this.selectedUid = card.dataset.uid ?? null;
          this.lastParamUid = null;
          if (this.activePage === "params") {
            this.rebuildParamTable(true);
          }
        });
      });
    }

    // 增量原地刷新每个卡片的数值与状态，避免 30Hz 重建 DOM 导致点击丢失
    for (const m of motors) {
      const card = host.querySelector<HTMLElement>(`.motor-card[data-uid="${CSS.escape(m.config.uid)}"]`);
      if (!card) continue;
      const st = m.state;
      const stripe = st.has_fault ? "#E5534B" : st.enabled ? "#4CC39A" : st.online ? "#669DF6" : "#64748B";
      const dotCls = st.has_fault ? "pulse-dot fault" : st.enabled ? "pulse-dot active" : st.online ? "pulse-dot online" : "pulse-dot";
      const idTxt = ["DJI", "LK", "BM"].includes(m.config.brand)
        ? `#${m.config.tx_id}`
        : `0x${m.config.tx_id.toString(16).toUpperCase()}`;
      const posTxt = this.useDegRpm
        ? `${st.pos_rad >= 0 ? "+" : ""}${(st.pos_rad * RAD_TO_DEG).toFixed(1)}°`
        : `${st.pos_rad >= 0 ? "+" : ""}${st.pos_rad.toFixed(2)} rad`;

      card.classList.toggle("selected", m.config.uid === this.selectedUid);
      card.style.setProperty("--stripe", stripe);
      const dot = card.querySelector<HTMLElement>('[data-role="dot"]');
      if (dot && dot.className !== dotCls) dot.className = dotCls;
      const badge = card.querySelector<HTMLElement>('[data-role="badge"]');
      if (badge) badge.setAttribute("style", brandStyle(m.config.brand, this.dark));
      const meta = card.querySelector<HTMLElement>('[data-role="meta"]');
      const metaTxt = `${idTxt} · ${st.state_text} · ${Math.round(st.mos_temp_c)}℃`;
      if (meta && meta.textContent !== metaTxt) meta.textContent = metaTxt;
      const pos = card.querySelector<HTMLElement>('[data-role="pos"]');
      if (pos && pos.textContent !== posTxt) pos.textContent = posTxt;
    }
  }

  private renderFleetTable(motors: MotorSummary[]): void {
    const tbody = $("fleet-tbody");
    tbody.innerHTML = motors
      .map((m) => {
        const st = m.state;
        const posTxt = this.useDegRpm
          ? `${st.pos_rad >= 0 ? "+" : ""}${(st.pos_rad * RAD_TO_DEG).toFixed(1)}°`
          : `${st.pos_rad >= 0 ? "+" : ""}${st.pos_rad.toFixed(2)} rad`;
        const velTxt = this.useDegRpm
          ? `${st.vel_rad_s >= 0 ? "+" : ""}${(st.vel_rad_s * RAD_S_TO_RPM).toFixed(1)} RPM`
          : `${st.vel_rad_s >= 0 ? "+" : ""}${st.vel_rad_s.toFixed(2)} rad/s`;
        return `<tr data-uid="${escapeHtml(m.config.uid)}" style="cursor:pointer">
          <td>${escapeHtml(m.config.name)}</td>
          <td>${m.config.brand} / ${escapeHtml(m.config.model)}</td>
          <td class="mono">0x${m.config.tx_id.toString(16).toUpperCase()} / 0x${m.config.rx_id.toString(16).toUpperCase()}</td>
          <td style="color:${st.online ? "var(--success)" : "var(--text-muted)"}">${st.online ? "在线" : "离线"}</td>
          <td>${escapeHtml(st.state_text)}</td>
          <td class="mono">${posTxt}</td>
          <td class="mono">${velTxt}</td>
          <td class="mono">${st.torque_nm >= 0 ? "+" : ""}${st.torque_nm.toFixed(2)} N·m</td>
          <td style="color:${st.has_fault ? "var(--danger)" : "inherit"}">${Math.round(st.mos_temp_c)}℃ · ${escapeHtml(st.fault_text)}</td>
        </tr>`;
      })
      .join("");
    tbody.querySelectorAll<HTMLTableRowElement>("tr").forEach((tr) => {
      tr.addEventListener("dblclick", () => {
        this.selectedUid = tr.dataset.uid ?? null;
        this.switchPage("debug");
      });
    });
  }

  private rebuildParamTable(force: boolean): void {
    const m = this.selectedMotor();
    const tbody = $("param-tbody");
    if (!m) {
      $("param-title").textContent = "电机内部参数设置（请先选择达妙或灵足电机）";
      tbody.innerHTML = "";
      this.lastParamUid = null;
      return;
    }
    if (!force && this.lastParamUid === m.config.uid) return;
    this.lastParamUid = m.config.uid;
    $("param-title").textContent = `参数配置 · ${m.config.name} (${m.config.brand})`;
    const specs = this.currentParamSpecs(m);
    tbody.innerHTML = specs
      .map((s) => {
        const addrHex = s.address > 0xff ? `0x${s.address.toString(16).toUpperCase().padStart(4, "0")}` : `0x${s.address.toString(16).toUpperCase().padStart(2, "0")}`;
        const valCell = s.writable
          ? `<input class="param-input" type="text" data-param-addr="${s.address}" value="--"/>`
          : `<span class="mono" data-param-ro="${s.address}">--</span>`;
        return `<tr>
          <td class="mono">${addrHex}</td>
          <td class="mono">${escapeHtml(s.code)}</td>
          <td>${escapeHtml(s.label)}</td>
          <td>${valCell}</td>
          <td>${escapeHtml(s.unit)}</td>
          <td class="muted-cap">${escapeHtml(s.hint)}</td>
        </tr>`;
      })
      .join("");
    this.syncParamValues(m);
  }

  private syncParamValues(m: MotorSummary): void {
    for (const s of this.currentParamSpecs(m)) {
      const v = m.params[s.address];
      if (v === undefined) continue;
      const fmt = s.value_type === "float" ? Number(v.toPrecision(5)).toString() : String(Math.round(v));
      if (s.writable) {
        const inp = document.querySelector<HTMLInputElement>(`input[data-param-addr="${s.address}"]`);
        if (inp && document.activeElement !== inp) {
          inp.value = fmt;
        }
      } else {
        const sp = document.querySelector<HTMLElement>(`[data-param-ro="${s.address}"]`);
        if (sp) sp.textContent = fmt;
      }
    }
  }

  private renderCanTable(frames: UiSnapshot["can_frames"]): void {
    const tbody = $("can-tbody");
    const dirFilter = ($("can-dir-filter") as HTMLSelectElement).value;
    const rows = [...frames].reverse().filter((f) => dirFilter === "ALL" || f.direction === dirFilter);
    tbody.innerHTML = rows
      .map((f) => {
        const idStr = f.is_ext
          ? `0x${f.can_id.toString(16).toUpperCase().padStart(8, "0")}`
          : `0x${f.can_id.toString(16).toUpperCase().padStart(3, "0")}`;
        const hex = f.data.map((b) => b.toString(16).toUpperCase().padStart(2, "0")).join(" ");
        return `<tr>
          <td class="mono">${formatTime(f.timestamp)}</td>
          <td style="color:${f.direction === "TX" ? "#58C4F6" : "#4CC39A"};font-weight:700">${f.direction}</td>
          <td class="mono">${idStr}</td>
          <td>${f.is_ext ? "扩展" : "标准"}</td>
          <td class="mono">${hex}</td>
          <td>${escapeHtml(f.note)}</td>
        </tr>`;
      })
      .join("");
  }
}

new StudioApp();
