/** 示波器时间轴与纵轴独立缩放纯计算内核（对齐 Python test_scope_zoom 全部行为）。 */

export const SCOPE_MIN_X_SPAN = 0.05;
export const SCOPE_MAX_X_SPAN = 600.0;
export const SCOPE_MIN_Y_SPAN = 1e-3;
export const SCOPE_MAX_Y_SPAN = 1e6;

export type HitZone = "left" | "bottom" | "plot" | "other";

export interface PlotRect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface ScopeViewport {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  autoX: boolean;
  autoY: boolean;
  followXSpan: number | null;
}

export function createDefaultViewport(): ScopeViewport {
  return {
    xMin: 0,
    xMax: 10,
    yMin: -10,
    yMax: 10,
    autoX: true,
    autoY: true,
    followXSpan: null,
  };
}

export function hitTestZone(x: number, y: number, rect: PlotRect): HitZone {
  if (x < rect.left && y >= rect.top && y <= rect.bottom) {
    return "left";
  }
  if (y > rect.bottom && x >= rect.left && x <= rect.right) {
    return "bottom";
  }
  if (x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom) {
    return "plot";
  }
  return "other";
}

export function zoomAxis(vp: ScopeViewport, axis: "x" | "y", anchor: number, steps: number): void {
  const curLo = axis === "x" ? vp.xMin : vp.yMin;
  const curHi = axis === "x" ? vp.xMax : vp.yMax;
  const span = Math.max(curHi - curLo, 1e-9);
  const factor = Math.pow(0.85, steps);
  const minSpan = axis === "x" ? SCOPE_MIN_X_SPAN : SCOPE_MIN_Y_SPAN;
  const maxSpan = axis === "x" ? SCOPE_MAX_X_SPAN : SCOPE_MAX_Y_SPAN;
  const newSpan = Math.max(minSpan, Math.min(maxSpan, span * factor));
  const ratio = (anchor - curLo) / span;
  const newLo = anchor - ratio * newSpan;
  const newHi = newLo + newSpan;

  if (axis === "x") {
    vp.xMin = newLo;
    vp.xMax = newHi;
    vp.autoX = false;
    vp.followXSpan = newSpan;
    return;
  }
  vp.yMin = newLo;
  vp.yMax = newHi;
  vp.autoY = false;
}

export function applyWheelZoom(
  vp: ScopeViewport,
  zone: HitZone,
  anchorX: number,
  anchorY: number,
  deltaY: number,
  deltaX: number,
  ctrlKey: boolean,
  shiftKey: boolean,
): boolean {
  if (zone === "other") {
    return false;
  }
  const raw = deltaY !== 0 ? deltaY : deltaX;
  if (raw === 0) {
    return true;
  }
  // 向上滚轮（浏览器 deltaY < 0）为放大（正 steps），向下为缩小
  const steps = -raw / 120.0;
  if (zone === "bottom") {
    zoomAxis(vp, "x", anchorX, steps);
  } else if (zone === "left") {
    zoomAxis(vp, "y", anchorY, steps);
  } else if (ctrlKey) {
    zoomAxis(vp, "x", anchorX, steps);
  } else if (shiftKey) {
    zoomAxis(vp, "y", anchorY, steps);
  } else {
    zoomAxis(vp, "x", anchorX, steps);
    zoomAxis(vp, "y", anchorY, steps);
  }
  return true;
}

export function applyDoubleClickReset(vp: ScopeViewport, zone: HitZone): boolean {
  if (zone === "left") {
    vp.autoY = true;
    return true;
  }
  if (zone === "bottom") {
    vp.autoX = true;
    vp.followXSpan = null;
    return true;
  }
  if (zone === "plot") {
    vp.autoX = true;
    vp.autoY = true;
    vp.followXSpan = null;
    return true;
  }
  return false;
}

export function fitViewportToData(
  vp: ScopeViewport,
  ts: number[],
  visibleSeries: number[][],
  smoothAlpha = 1.0,
): void {
  if (ts.length === 0) {
    return;
  }
  const latest = ts[ts.length - 1];
  if (vp.followXSpan !== null) {
    vp.xMin = latest - vp.followXSpan;
    vp.xMax = latest;
  } else if (vp.autoX) {
    const first = ts[0];
    const span = Math.max(latest - first, 0.5);
    vp.xMin = first;
    vp.xMax = first + span;
  }

  if (vp.autoY) {
    // 仅统计当前可见时间窗 [xMin, xMax] 内的数据极值，局部放大时 Y 轴自动聚焦
    let lo = Infinity;
    let hi = -Infinity;
    for (const arr of visibleSeries) {
      const n = Math.min(arr.length, ts.length);
      for (let i = 0; i < n; i += 1) {
        if (ts[i] < vp.xMin || ts[i] > vp.xMax) continue;
        const v = arr[i];
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) {
      vp.yMin = -1;
      vp.yMax = 1;
      return;
    }
    const pad = Math.max((hi - lo) * 0.14, 0.5);
    const targetLo = lo - pad;
    const targetHi = hi + pad;
    const a = Math.max(0.05, Math.min(1.0, smoothAlpha));
    if (a >= 0.999 || !Number.isFinite(vp.yMin) || !Number.isFinite(vp.yMax)) {
      vp.yMin = targetLo;
      vp.yMax = targetHi;
    } else {
      // 扩张时更快响应防止裁切峰值，收缩时平滑阻尼防抖动
      const aLo = targetLo < vp.yMin ? Math.min(1, a * 2.2) : a;
      const aHi = targetHi > vp.yMax ? Math.min(1, a * 2.2) : a;
      vp.yMin += (targetLo - vp.yMin) * aLo;
      vp.yMax += (targetHi - vp.yMax) * aHi;
    }
  }
}

/** 二分查找最接近目标时间戳的采样点索引。 */
export function findNearestTimeIndex(ts: number[], targetT: number): number {
  const n = ts.length;
  if (n === 0) return -1;
  if (targetT <= ts[0]) return 0;
  if (targetT >= ts[n - 1]) return n - 1;
  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (ts[mid] <= targetT) lo = mid;
    else hi = mid;
  }
  return Math.abs(ts[lo] - targetT) <= Math.abs(ts[hi] - targetT) ? lo : hi;
}

/** 将示波器序列格式化为 UTF-8 CSV 文本（含目标参考列）。 */
export function formatScopeCsv(
  ts: number[],
  posRad: number[],
  velRadS: number[],
  torqueNm: number[],
  useDegRpm: boolean,
  targetDisp?: number[],
): string {
  const radToDeg = 180 / Math.PI;
  const radSToRpm = 60 / (2 * Math.PI);
  const hasTarget = targetDisp && targetDisp.length === ts.length;
  const header = useDegRpm
    ? `time_s,pos_deg,vel_rpm,torque_nm${hasTarget ? ",target" : ""}`
    : `time_s,pos_rad,vel_rad_s,torque_nm${hasTarget ? ",target" : ""}`;
  const lines = [header];
  for (let i = 0; i < ts.length; i += 1) {
    const p = useDegRpm ? posRad[i] * radToDeg : posRad[i];
    const v = useDegRpm ? velRadS[i] * radSToRpm : velRadS[i];
    const tail = hasTarget ? `,${targetDisp[i].toFixed(4)}` : "";
    lines.push(`${ts[i].toFixed(4)},${p.toFixed(4)},${v.toFixed(4)},${torqueNm[i].toFixed(4)}${tail}`);
  }
  return `${lines.join("\n")}\n`;
}
