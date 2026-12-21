/** 羽化极光字符矩阵波纹背景（支持完整光效 / 静默省电切换与双主题配色）。 */

const GLYPHS = "0123456789ABCDEFabcdefx:+-=/.·";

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
  private width = 0;
  private height = 0;
  private cols = 0;
  private rows = 0;
  private chars: string[] = [];
  private mx = -9999;
  private my = -9999;
  private fullFx = true;
  private dark = true;
  private ripples: Ripple[] = [];
  private lastTs = 0;
  private fps = 60;
  private frameCount = 0;
  private fpsTimer = 0;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("无法创建背景 Canvas 2D 上下文");
    }
    this.ctx = ctx;
    this.resize();
    window.addEventListener("resize", () => this.resize());
    window.addEventListener("mousemove", (e) => {
      this.mx = e.clientX;
      this.my = e.clientY;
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
      if (this.ripples.length > 5) {
        this.ripples.shift();
      }
    });
    requestAnimationFrame((t) => this.tick(t));
  }

  public setFullFx(enabled: boolean): void {
    this.fullFx = enabled;
    if (!enabled) {
      this.ripples = [];
    }
  }

  public setDark(dark: boolean): void {
    this.dark = dark;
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

    const stepX = 16;
    const stepY = 20;
    this.cols = Math.ceil(this.width / stepX) + 1;
    this.rows = Math.ceil(this.height / stepY) + 1;
    this.chars = Array.from({ length: this.cols * this.rows }, (_, i) =>
      GLYPHS[(i * 7 + (i >> 3) * 13) % GLYPHS.length],
    );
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

    for (const r of this.ripples) {
      r.r += 340 * dt;
      r.alpha -= 0.72 * dt;
    }
    this.ripples = this.ripples.filter((r) => r.alpha > 0.02);

    this.draw();
    requestAnimationFrame((t) => this.tick(t));
  }

  private draw(): void {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.width, this.height);

    const stepX = 16;
    const stepY = 20;
    ctx.font = '11px "Cascadia Mono", Consolas, monospace';
    ctx.textBaseline = "top";

    const baseFill = this.dark ? "rgba(130, 152, 198, 0.095)" : "rgba(30, 58, 110, 0.075)";
    ctx.fillStyle = baseFill;
    for (let r = 0; r < this.rows; r += 1) {
      const y = r * stepY;
      for (let c = 0; c < this.cols; c += 1) {
        ctx.fillText(this.chars[r * this.cols + c], c * stepX, y);
      }
    }

    if (!this.fullFx) {
      return;
    }

    // 光标柔光与点击波纹点亮附近字符
    const radius = 155;
    const cMin = Math.max(0, Math.floor((this.mx - radius) / stepX));
    const cMax = Math.min(this.cols - 1, Math.ceil((this.mx + radius) / stepX));
    const rMin = Math.max(0, Math.floor((this.my - radius) / stepY));
    const rMax = Math.min(this.rows - 1, Math.ceil((this.my + radius) / stepY));

    for (let r = rMin; r <= rMax; r += 1) {
      const y = r * stepY;
      for (let c = cMin; c <= cMax; c += 1) {
        const x = c * stepX;
        const d = Math.hypot(x - this.mx, y - this.my);
        if (d < radius) {
          const a = (1 - d / radius) * (this.dark ? 0.55 : 0.35);
          ctx.fillStyle = this.dark
            ? `rgba(88, 196, 246, ${a.toFixed(3)})`
            : `rgba(37, 99, 235, ${a.toFixed(3)})`;
          ctx.fillText(this.chars[r * this.cols + c], x, y);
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
