/** 羽化极光字符矩阵波纹背景（离屏静态底图缓存 + 局部光标/波纹点亮，静默模式零重绘）。 */

const GLYPHS = "0123456789ABCDEFabcdefx:+-=/.·";
const STEP_X = 16;
const STEP_Y = 20;

interface Ripple {
  x: number;
  y: number;
  r: number;
  alpha: number;
  hue: string;
}

export class AmbientBackdrop {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly baseCanvas: HTMLCanvasElement;
  private readonly baseCtx: CanvasRenderingContext2D;
  private width = 0;
  private height = 0;
  private cols = 0;
  private rows = 0;
  private chars: string[] = [];
  private mx = -9999;
  private my = -9999;
  private fullFx = true;
  private dark = true;
  private dirty = true;
  private ripples: Ripple[] = [];
  private lastTs = 0;
  private fps = 60;
  private frameCount = 0;
  private fpsTimer = 0;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("无法创建背景 Canvas 2D 上下文");
    this.ctx = ctx;

    this.baseCanvas = document.createElement("canvas");
    const bctx = this.baseCanvas.getContext("2d");
    if (!bctx) throw new Error("无法创建离屏背景 Canvas 上下文");
    this.baseCtx = bctx;

    this.resize();
    window.addEventListener("resize", () => this.resize());
    window.addEventListener("mousemove", (e) => {
      this.mx = e.clientX;
      this.my = e.clientY;
      if (this.fullFx) this.dirty = true;
    });
    window.addEventListener("mouseleave", () => {
      this.mx = -9999;
      this.my = -9999;
      if (this.fullFx) this.dirty = true;
    });
    window.addEventListener("mousedown", (e) => {
      if (!this.fullFx) return;
      const hues = ["#58C4F6", "#669DF6", "#9B72CB", "#4CC39A"];
      this.ripples.push({
        x: e.clientX,
        y: e.clientY,
        r: 12,
        alpha: 0.72,
        hue: hues[this.ripples.length % hues.length],
      });
      if (this.ripples.length > 5) this.ripples.shift();
      this.dirty = true;
    });
    requestAnimationFrame((t) => this.tick(t));
  }

  public setFullFx(enabled: boolean): void {
    this.fullFx = enabled;
    if (!enabled) this.ripples = [];
    this.dirty = true;
  }

  public setDark(dark: boolean): void {
    if (this.dark === dark) return;
    this.dark = dark;
    this.rebuildBaseCache();
    this.dirty = true;
  }

  public measuredFps(): number {
    return this.fps;
  }

  private resize(): void {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = window.innerWidth;
    this.height = window.innerHeight;
    this.canvas.width = Math.floor(this.width * dpr);
    this.canvas.height = Math.floor(this.height * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    this.baseCanvas.width = this.canvas.width;
    this.baseCanvas.height = this.canvas.height;
    this.baseCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

    this.cols = Math.ceil(this.width / STEP_X) + 1;
    this.rows = Math.ceil(this.height / STEP_Y) + 1;
    this.chars = Array.from({ length: this.cols * this.rows }, (_, i) =>
      GLYPHS[(i * 7 + (i >> 3) * 13) % GLYPHS.length],
    );
    this.rebuildBaseCache();
    this.dirty = true;
  }

  private rebuildBaseCache(): void {
    const ctx = this.baseCtx;
    ctx.clearRect(0, 0, this.width, this.height);
    ctx.font = '11px "Cascadia Mono", Consolas, monospace';
    ctx.textBaseline = "top";
    ctx.fillStyle = this.dark ? "rgba(136, 162, 214, 0.145)" : "rgba(30, 58, 110, 0.11)";
    for (let r = 0; r < this.rows; r += 1) {
      const y = r * STEP_Y;
      const rowOffset = r * this.cols;
      for (let c = 0; c < this.cols; c += 1) {
        ctx.fillText(this.chars[rowOffset + c], c * STEP_X, y);
      }
    }
  }

  private tick(ts: number): void {
    const dt = this.lastTs ? Math.min(0.05, (ts - this.lastTs) / 1000) : 0.016;
    this.lastTs = ts;
    this.frameCount += 1;
    this.fpsTimer += dt;
    if (this.fpsTimer >= 0.5) {
      this.fps = Math.round(this.frameCount / this.fpsTimer);
      this.frameCount = 0;
      this.fpsTimer = 0;
    }

    if (this.ripples.length > 0) {
      for (const r of this.ripples) {
        r.r += 340 * dt;
        r.alpha -= 0.72 * dt;
      }
      this.ripples = this.ripples.filter((r) => r.alpha > 0.02);
      this.dirty = true;
    }

    if (this.dirty) {
      this.dirty = false;
      this.draw();
    }
    requestAnimationFrame((t) => this.tick(t));
  }

  private draw(): void {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.width, this.height);
    ctx.drawImage(this.baseCanvas, 0, 0, this.width, this.height);

    if (!this.fullFx) return;

    ctx.font = '11px "Cascadia Mono", Consolas, monospace';
    ctx.textBaseline = "top";
    const radius = 155;
    if (this.mx > -radius && this.my > -radius) {
      const cMin = Math.max(0, Math.floor((this.mx - radius) / STEP_X));
      const cMax = Math.min(this.cols - 1, Math.ceil((this.mx + radius) / STEP_X));
      const rMin = Math.max(0, Math.floor((this.my - radius) / STEP_Y));
      const rMax = Math.min(this.rows - 1, Math.ceil((this.my + radius) / STEP_Y));
      for (let r = rMin; r <= rMax; r += 1) {
        const y = r * STEP_Y;
        const rowOffset = r * this.cols;
        for (let c = cMin; c <= cMax; c += 1) {
          const x = c * STEP_X;
          const d = Math.hypot(x - this.mx, y - this.my);
          if (d < radius) {
            const a = (1 - d / radius) * (this.dark ? 0.55 : 0.35);
            ctx.fillStyle = this.dark
              ? `rgba(88, 196, 246, ${a.toFixed(3)})`
              : `rgba(37, 99, 235, ${a.toFixed(3)})`;
            ctx.fillText(this.chars[rowOffset + c], x, y);
          }
        }
      }
    }

    for (const rip of this.ripples) {
      ctx.save();
      ctx.strokeStyle = rip.hue;
      ctx.globalAlpha = Math.max(0, rip.alpha * 0.45);
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(rip.x, rip.y, rip.r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
  }
}
