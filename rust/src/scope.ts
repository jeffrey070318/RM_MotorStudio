/** 60fps 高分屏 Canvas 实时示波器（发光曲线 + 单轴/双轴独立滚轮缩放 + 拖拽平移 + 双击复位）。 */

import {
  applyDoubleClickReset,
  applyWheelZoom,
  createDefaultViewport,
  fitViewportToData,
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
  private series: ScopeSeries = { t: [], pos: [], vel: [], torque: [] };
  private dragging = false;
  private dragStartX = 0;
  private dragStartY = 0;
  private dragXMin = 0;
  private dragXMax = 0;
  private dragYMin = 0;
  private dragYMax = 0;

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

  public setChannelVisible(channel: "pos" | "vel" | "tau", visible: boolean): void {
    if (channel === "pos") this.showPos = visible;
    if (channel === "vel") this.showVel = visible;
    if (channel === "tau") this.showTau = visible;
    this.draw();
  }

  public resetAxes(): void {
    applyDoubleClickReset(this.vp, "plot");
    this.updateViewport();
    this.draw();
  }

  public updateData(series: ScopeSeries): void {
    if (this.paused) {
      return;
    }
    this.series = series;
    this.updateViewport();
    this.draw();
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

  private displayedSeries(): { pos: number[]; vel: number[]; tau: number[] } {
    const pos = this.useDegRpm ? this.series.pos.map((v) => v * RAD_TO_DEG) : this.series.pos;
    const vel = this.useDegRpm ? this.series.vel.map((v) => v * RAD_S_TO_RPM) : this.series.vel;
    return { pos, vel, tau: this.series.torque };
  }

  private updateViewport(): void {
    const { pos, vel, tau } = this.displayedSeries();
    const visible: number[][] = [];
    if (this.showPos) visible.push(pos);
    if (this.showVel) visible.push(vel);
    if (this.showTau) visible.push(tau);
    fitViewportToData(this.vp, this.series.t, visible);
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

    const { pos, vel, tau } = this.displayedSeries();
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

    ctx.restore();
  }
}
