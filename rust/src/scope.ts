/** 60fps 高分屏 Canvas 实时示波器（发光曲线 + 单轴/双轴独立滚轮缩放 + 拖拽平移 + 双击复位）。 */

import {
  applyDoubleClickReset,
  applyWheelZoom,
  createDefaultViewport,
  findNearestTimeIndex,
  fitViewportToData,
  formatScopeCsv,
  hitTestZone,
  type PlotRect,
  type ScopeViewport,
} from "./scope_math";
import type { ScopeSeries } from "./types";

const RAD_TO_DEG = 180 / Math.PI;
const RAD_S_TO_RPM = 60 / (2 * Math.PI);

export class MotorScope {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly vp: ScopeViewport = createDefaultViewport();
  private width = 800;
  private height = 240;
  private paused = false;
  private useDegRpm = true;
  private showPos = true;
  private showVel = true;
  private showTau = true;
  private showTarget = true;
  private series: ScopeSeries = { t: [], pos: [], vel: [], torque: [], target: [], target_mode: "idle" };
  private dragging = false;
  private dragStartX = 0;
  private dragStartY = 0;
  private dragXMin = 0;
  private dragXMax = 0;
  private dragYMin = 0;
  private dragYMax = 0;
  private hoverX: number | null = null;
  private hoverY: number | null = null;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("无法创建示波器 Canvas 2D 上下文");
    }
    this.ctx = ctx;

    const ro = new ResizeObserver(() => this.resize());
    ro.observe(canvas);
    this.resize();
    this.bindEvents();
  }

  public setUnitMode(useDegRpm: boolean): void {
    this.useDegRpm = useDegRpm;
    this.draw();
  }

  public setPaused(paused: boolean): void {
    this.paused = paused;
  }

  public setChannelVisible(channel: "pos" | "vel" | "tau" | "target", visible: boolean): void {
    if (channel === "pos") this.showPos = visible;
    if (channel === "vel") this.showVel = visible;
    if (channel === "tau") this.showTau = visible;
    if (channel === "target") this.showTarget = visible;
    this.draw();
  }

  public resetAxes(): void {
    applyDoubleClickReset(this.vp, "plot");
    this.updateViewport(1.0);
    this.draw();
  }

  /** 设置滚动时间窗预设（传 null 恢复全历史自适应）。 */
  public setTimeWindow(spanSec: number | null): void {
    this.vp.followXSpan = spanSec;
    this.vp.autoX = spanSec === null;
    this.vp.autoY = true;
    this.updateViewport(1.0);
    this.draw();
  }

  public updateData(series: ScopeSeries): void {
    if (this.paused) {
      return;
    }
    this.series = series;
    this.updateViewport(0.22);
    this.draw();
  }

  public exportCsv(motorName: string): boolean {
    if (this.series.t.length === 0) return false;
    const { target } = this.displayedSeries();
    const csv = formatScopeCsv(
      this.series.t,
      this.series.pos,
      this.series.vel,
      this.series.torque,
      this.useDegRpm,
      target.length === this.series.t.length ? target : undefined,
    );
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safeName = motorName.replaceAll(/[^a-zA-Z0-9_\u4e00-\u9fa5-]+/g, "_");
    a.href = url;
    a.download = `${safeName || "motor"}_scope.csv`;
    a.click();
    URL.revokeObjectURL(url);
    return true;
  }

  private plotRect(): PlotRect {
    return {
      left: 58,
      top: 14,
      right: Math.max(120, this.width - 14),
      bottom: Math.max(80, this.height - 28),
    };
  }

  private resize(): void {
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = rect.width;
    this.height = rect.height;
    this.canvas.width = Math.floor(rect.width * dpr);
    this.canvas.height = Math.floor(rect.height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw();
  }

  private displayedSeries(): { pos: number[]; vel: number[]; tau: number[]; target: number[] } {
    const pos = this.useDegRpm ? this.series.pos.map((v) => v * RAD_TO_DEG) : this.series.pos;
    const vel = this.useDegRpm ? this.series.vel.map((v) => v * RAD_S_TO_RPM) : this.series.vel;
    const mode = this.series.target_mode;
    const target = this.series.target.map((v) => {
      if (!this.useDegRpm) return v;
      if (mode === "velocity") return v * RAD_S_TO_RPM;
      if (mode === "torque") return v;
      return v * RAD_TO_DEG;
    });
    return { pos, vel, tau: this.series.torque, target };
  }

  private updateViewport(smoothAlpha = 1.0): void {
    const { pos, vel, tau, target } = this.displayedSeries();
    const visible: number[][] = [];
    if (this.showPos) visible.push(pos);
    if (this.showVel) visible.push(vel);
    if (this.showTau) visible.push(tau);
    if (this.showTarget && this.series.target_mode !== "idle") visible.push(target);
    fitViewportToData(this.vp, this.series.t, visible, smoothAlpha);
  }

  private bindEvents(): void {
    this.canvas.addEventListener(
      "wheel",
      (ev) => {
        const box = this.canvas.getBoundingClientRect();
        const x = ev.clientX - box.left;
        const y = ev.clientY - box.top;
        const pr = this.plotRect();
        const zone = hitTestZone(x, y, pr);
        if (zone === "other") return;
        ev.preventDefault();
        const ax =
          this.vp.xMin + ((x - pr.left) / Math.max(1, pr.right - pr.left)) * (this.vp.xMax - this.vp.xMin);
        const ay =
          this.vp.yMax - ((y - pr.top) / Math.max(1, pr.bottom - pr.top)) * (this.vp.yMax - this.vp.yMin);
        applyWheelZoom(this.vp, zone, ax, ay, ev.deltaY, ev.deltaX, ev.ctrlKey, ev.shiftKey);
        this.draw();
      },
      { passive: false },
    );

    this.canvas.addEventListener("dblclick", (ev) => {
      const box = this.canvas.getBoundingClientRect();
      const zone = hitTestZone(ev.clientX - box.left, ev.clientY - box.top, this.plotRect());
      if (applyDoubleClickReset(this.vp, zone)) {
        this.updateViewport();
        this.draw();
      }
    });

    this.canvas.addEventListener("mousedown", (ev) => {
      if (ev.button !== 0) return;
      const box = this.canvas.getBoundingClientRect();
      const x = ev.clientX - box.left;
      const y = ev.clientY - box.top;
      if (hitTestZone(x, y, this.plotRect()) !== "plot") return;
      this.dragging = true;
      this.dragStartX = x;
      this.dragStartY = y;
      this.dragXMin = this.vp.xMin;
      this.dragXMax = this.vp.xMax;
      this.dragYMin = this.vp.yMin;
      this.dragYMax = this.vp.yMax;
    });

    window.addEventListener("mousemove", (ev) => {
      if (!this.dragging) return;
      const box = this.canvas.getBoundingClientRect();
      const pr = this.plotRect();
      const dx = ev.clientX - box.left - this.dragStartX;
      const dy = ev.clientY - box.top - this.dragStartY;
      const sx = (dx / Math.max(1, pr.right - pr.left)) * (this.dragXMax - this.dragXMin);
      const sy = (dy / Math.max(1, pr.bottom - pr.top)) * (this.dragYMax - this.dragYMin);
      this.vp.xMin = this.dragXMin - sx;
      this.vp.xMax = this.dragXMax - sx;
      this.vp.yMin = this.dragYMin + sy;
      this.vp.yMax = this.dragYMax + sy;
      this.vp.autoX = false;
      this.vp.autoY = false;
      this.vp.followXSpan = null;
      this.draw();
    });

    this.canvas.addEventListener("mousemove", (ev) => {
      if (this.dragging) return;
      const box = this.canvas.getBoundingClientRect();
      const x = ev.clientX - box.left;
      const y = ev.clientY - box.top;
      if (hitTestZone(x, y, this.plotRect()) === "plot") {
        this.hoverX = x;
        this.hoverY = y;
      } else {
        this.hoverX = null;
        this.hoverY = null;
      }
      this.draw();
    });

    this.canvas.addEventListener("mouseleave", () => {
      if (this.hoverX !== null || this.hoverY !== null) {
        this.hoverX = null;
        this.hoverY = null;
        this.draw();
      }
    });

    window.addEventListener("mouseup", () => {
      this.dragging = false;
    });
  }

  public draw(): void {
    const ctx = this.ctx;
    const style = getComputedStyle(document.documentElement);
    const bg = style.getPropertyValue("--plot-bg").trim() || "#0b0e15";
    const axisColor = style.getPropertyValue("--plot-axis").trim() || "#7f899e";
    const gridColor = style.getPropertyValue("--plot-grid").trim() || "rgba(127,137,158,0.14)";
    const cPos = style.getPropertyValue("--curve-pos").trim() || "#58c4f6";
    const cVel = style.getPropertyValue("--curve-vel").trim() || "#4cc39a";
    const cTau = style.getPropertyValue("--curve-tau").trim() || "#f2b84b";

    const pr = this.plotRect();
    const pw = pr.right - pr.left;
    const ph = pr.bottom - pr.top;

    ctx.clearRect(0, 0, this.width, this.height);
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, this.width, this.height);

    // 网格与刻度
    ctx.font = '10.5px "Cascadia Mono", Consolas, monospace';
    ctx.strokeStyle = gridColor;
    ctx.lineWidth = 1;

    const yTicks = 5;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let i = 0; i <= yTicks; i += 1) {
      const frac = i / yTicks;
      const y = pr.top + frac * ph;
      const val = this.vp.yMax - frac * (this.vp.yMax - this.vp.yMin);
      ctx.beginPath();
      ctx.moveTo(pr.left, y);
      ctx.lineTo(pr.right, y);
      ctx.stroke();
      ctx.fillStyle = axisColor;
      ctx.fillText(val.toFixed(Math.abs(val) >= 100 ? 0 : 1), pr.left - 7, y);
    }

    const xTicks = 6;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let i = 0; i <= xTicks; i += 1) {
      const frac = i / xTicks;
      const x = pr.left + frac * pw;
      const val = this.vp.xMin + frac * (this.vp.xMax - this.vp.xMin);
      ctx.beginPath();
      ctx.moveTo(x, pr.top);
      ctx.lineTo(x, pr.bottom);
      ctx.stroke();
      ctx.fillStyle = axisColor;
      ctx.fillText(`${val.toFixed(1)}s`, x, pr.bottom + 7);
    }

    // 0 基准参考线
    if (this.vp.yMin < 0 && this.vp.yMax > 0) {
      const zeroY = pr.bottom - ((0 - this.vp.yMin) / Math.max(this.vp.yMax - this.vp.yMin, 1e-9)) * ph;
      ctx.save();
      ctx.strokeStyle = axisColor;
      ctx.globalAlpha = 0.35;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(pr.left, zeroY);
      ctx.lineTo(pr.right, zeroY);
      ctx.stroke();
      ctx.restore();
    }

    // 坐标轴边框
    ctx.strokeStyle = axisColor;
    ctx.globalAlpha = 0.45;
    ctx.beginPath();
    ctx.moveTo(pr.left, pr.top);
    ctx.lineTo(pr.left, pr.bottom);
    ctx.lineTo(pr.right, pr.bottom);
    ctx.stroke();
    ctx.globalAlpha = 1;

    // 曲线绘制
    const ts = this.series.t;
    if (ts.length < 2) {
      ctx.fillStyle = axisColor;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("等待电机遥测波形（滚轮缩放，双击画布或坐标轴复位）", pr.left + pw / 2, pr.top + ph / 2);
      return;
    }

    const { pos, vel, tau, target } = this.displayedSeries();
    const xSpan = Math.max(this.vp.xMax - this.vp.xMin, 1e-9);
    const ySpan = Math.max(this.vp.yMax - this.vp.yMin, 1e-9);
    const toX = (t: number) => pr.left + ((t - this.vp.xMin) / xSpan) * pw;
    const toY = (v: number) => pr.bottom - ((v - this.vp.yMin) / ySpan) * ph;

    ctx.save();
    ctx.beginPath();
    ctx.rect(pr.left, pr.top, pw, ph);
    ctx.clip();

    const drawCurve = (vals: number[], color: string, fillAlpha: number) => {
      // 底层柔光
      ctx.beginPath();
      for (let i = 0; i < ts.length; i += 1) {
        const x = toX(ts[i]);
        const y = toY(vals[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = color;
      ctx.globalAlpha = 0.22;
      ctx.lineWidth = 5.5;
      ctx.stroke();

      // 顶层锐利主线
      ctx.globalAlpha = 1;
      ctx.lineWidth = 2.0;
      ctx.stroke();

      if (fillAlpha > 0) {
        const zeroY = Math.max(pr.top, Math.min(pr.bottom, toY(0)));
        ctx.lineTo(toX(ts[ts.length - 1]), zeroY);
        ctx.lineTo(toX(ts[0]), zeroY);
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.globalAlpha = fillAlpha;
        ctx.fill();
        ctx.globalAlpha = 1;
      }
    };

    if (this.showPos) drawCurve(pos, cPos, 0.08);
    if (this.showVel) drawCurve(vel, cVel, 0.06);
    if (this.showTau) drawCurve(tau, cTau, 0);

    if (this.showTarget && this.series.target_mode !== "idle" && target.length === ts.length) {
      ctx.save();
      ctx.beginPath();
      for (let i = 0; i < ts.length; i += 1) {
        const x = toX(ts[i]);
        const y = toY(target[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = "#E2E8F0";
      ctx.globalAlpha = 0.78;
      ctx.lineWidth = 1.5;
      ctx.setLineDash([6, 4]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.restore();
    }

    // 悬停十字准星与精确数值浮窗
    if (this.hoverX !== null && this.hoverY !== null) {
      const targetT = this.vp.xMin + ((this.hoverX - pr.left) / Math.max(1, pw)) * xSpan;
      const idx = findNearestTimeIndex(ts, targetT);
      if (idx >= 0) {
        const sx = toX(ts[idx]);
        ctx.save();
        ctx.strokeStyle = axisColor;
        ctx.globalAlpha = 0.55;
        ctx.setLineDash([4, 4]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(sx, pr.top);
        ctx.lineTo(sx, pr.bottom);
        ctx.moveTo(pr.left, this.hoverY);
        ctx.lineTo(pr.right, this.hoverY);
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;

        // 在各可见通道交点绘制发光采样圆点
        const drawDot = (val: number, color: string) => {
          const sy = toY(val);
          if (sy < pr.top || sy > pr.bottom) return;
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(sx, sy, 3.6, 0, Math.PI * 2);
          ctx.fill();
        };
        if (this.showPos) drawDot(pos[idx], cPos);
        if (this.showVel) drawDot(vel[idx], cVel);
        if (this.showTau) drawDot(tau[idx], cTau);

        const pUnit = this.useDegRpm ? "°" : "rad";
        const vUnit = this.useDegRpm ? "RPM" : "rad/s";
        const hasTgt = this.showTarget && this.series.target_mode !== "idle" && target.length === ts.length;
        const lines = [
          `t = ${ts[idx].toFixed(3)} s`,
          ...(this.showPos ? [`位置: ${pos[idx].toFixed(2)} ${pUnit}`] : []),
          ...(this.showVel ? [`速度: ${vel[idx].toFixed(2)} ${vUnit}`] : []),
          ...(this.showTau ? [`力矩: ${tau[idx].toFixed(2)} N·m`] : []),
          ...(hasTgt ? [`目标: ${target[idx].toFixed(2)}`] : []),
        ];
        const boxW = 148;
        const boxH = 14 + lines.length * 16;
        const bx = sx + 12 + boxW > pr.right ? sx - boxW - 12 : sx + 12;
        const by = Math.max(pr.top + 6, Math.min(pr.bottom - boxH - 6, this.hoverY - boxH / 2));
        ctx.fillStyle = "rgba(12, 16, 26, 0.88)";
        ctx.strokeStyle = "rgba(102, 157, 246, 0.45)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(bx, by, boxW, boxH, 8);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = "#E8EEF8";
        ctx.textAlign = "left";
        ctx.textBaseline = "top";
        lines.forEach((line, li) => {
          ctx.fillText(line, bx + 9, by + 7 + li * 16);
        });
        ctx.restore();
      }
    }

    ctx.restore();

    // 坐标轴高亮读数徽章（参考 EmberProbe drawAxisBadge）
    if (this.hoverX !== null && this.hoverY !== null) {
      const hoverT = this.vp.xMin + ((this.hoverX - pr.left) / Math.max(1, pw)) * xSpan;
      const hoverYVal = this.vp.yMax - ((this.hoverY - pr.top) / Math.max(1, ph)) * ySpan;
      const drawAxisBadge = (text: string, x: number, y: number, w: number) => {
        ctx.save();
        ctx.fillStyle = "rgba(24, 36, 58, 0.95)";
        ctx.strokeStyle = "#669DF6";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(x, y - 9, w, 18, 4);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#E8EEF8";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(text, x + w / 2, y);
        ctx.restore();
      };
      const bx = Math.max(pr.left, Math.min(pr.right - 56, this.hoverX - 28));
      drawAxisBadge(`${hoverT.toFixed(2)}s`, bx, pr.bottom + 14, 56);
      drawAxisBadge(hoverYVal.toFixed(Math.abs(hoverYVal) >= 100 ? 0 : 1), 2, this.hoverY, pr.left - 6);
    }
  }
}
