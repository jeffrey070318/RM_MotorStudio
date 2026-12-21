import assert from "node:assert/strict";
import test from "node:test";
import {
  SCOPE_MAX_X_SPAN,
  SCOPE_MIN_X_SPAN,
  SCOPE_MIN_Y_SPAN,
  applyDoubleClickReset,
  applyWheelZoom,
  createDefaultViewport,
  findNearestTimeIndex,
  fitViewportToData,
  formatScopeCsv,
  hitTestZone,
} from "./scope_math.ts";

const RECT = { left: 56, top: 16, right: 800, bottom: 260 };

test("时间轴区域滚轮仅缩放 X 轴且锚点不动", () => {
  const vp = createDefaultViewport();
  const anchor = 7.5;
  assert.equal(hitTestZone(400, 276, RECT), "bottom");
  applyWheelZoom(vp, "bottom", anchor, 0, -120, 0, false, false);
  assert.ok(vp.xMax - vp.xMin < 10);
  assert.equal(vp.yMin, -10);
  assert.equal(vp.yMax, 10);
  assert.equal(vp.autoY, true);
  assert.ok(Math.abs((anchor - vp.xMin) / (vp.xMax - vp.xMin) - 0.75) < 1e-6);
});

test("纵轴区域滚轮仅缩放 Y 轴且保持 X 自动跟随", () => {
  const vp = createDefaultViewport();
  assert.equal(hitTestZone(24, 120, RECT), "left");
  applyWheelZoom(vp, "left", 5, 4, -120, 0, false, false);
  assert.ok(vp.yMax - vp.yMin < 20);
  assert.equal(vp.xMin, 0);
  assert.equal(vp.xMax, 10);
  assert.equal(vp.autoX, true);
});

test("画布内默认双轴缩放，Ctrl 仅缩 X，Shift 仅缩 Y", () => {
  const vp = createDefaultViewport();
  applyWheelZoom(vp, "plot", 5, 0, -120, 0, false, false);
  const sx1 = vp.xMax - vp.xMin;
  const sy1 = vp.yMax - vp.yMin;
  assert.ok(sx1 < 10 && sy1 < 20);

  applyWheelZoom(vp, "plot", 5, 0, -120, 0, true, false);
  assert.ok(vp.xMax - vp.xMin < sx1);
  assert.equal(vp.yMax - vp.yMin, sy1);

  const sx2 = vp.xMax - vp.xMin;
  applyWheelZoom(vp, "plot", 5, 0, 0, -120, false, true);
  assert.equal(vp.xMax - vp.xMin, sx2);
  assert.ok(vp.yMax - vp.yMin < sy1);
});

test("缩放时间轴后自动跟随最新时间戳且双击可分别复位", () => {
  const vp = createDefaultViewport();
  const ts1 = Array.from({ length: 51 }, (_, i) => i * 0.1);
  fitViewportToData(vp, ts1, [ts1]);
  applyWheelZoom(vp, "bottom", 2.5, 0, -240, 0, false, false);
  const span = vp.xMax - vp.xMin;

  const ts2 = Array.from({ length: 71 }, (_, i) => 5.0 + i * 0.1);
  fitViewportToData(vp, ts2, [ts2.map(() => 1.0)]);
  assert.ok(Math.abs(vp.xMax - vp.xMin - span) < 1e-6);
  assert.equal(vp.xMax, ts2[ts2.length - 1]);

  applyWheelZoom(vp, "left", 0, 1, -120, 0, false, false);
  assert.equal(vp.autoX, false);
  assert.equal(vp.autoY, false);

  applyDoubleClickReset(vp, "left");
  assert.equal(vp.autoX, false);
  assert.equal(vp.autoY, true);

  applyDoubleClickReset(vp, "bottom");
  assert.equal(vp.autoX, true);
  assert.equal(vp.followXSpan, null);
});

test("连续极端滚轮缩放限制在安全上下限内", () => {
  const vp = createDefaultViewport();
  for (let i = 0; i < 80; i += 1) {
    applyWheelZoom(vp, "plot", 5, 0, -600, 0, false, false);
  }
  assert.ok(vp.xMax - vp.xMin >= SCOPE_MIN_X_SPAN * 0.99);
  assert.ok(vp.yMax - vp.yMin >= SCOPE_MIN_Y_SPAN * 0.99);

  for (let i = 0; i < 120; i += 1) {
    applyWheelZoom(vp, "plot", 5, 0, 600, 0, false, false);
  }
  assert.ok(vp.xMax - vp.xMin <= SCOPE_MAX_X_SPAN * 1.01);
});

test("最近时间戳二分查找与 CSV 导出格式正确", () => {
  const ts = [0.0, 0.5, 1.0, 2.0];
  assert.equal(findNearestTimeIndex(ts, -1), 0);
  assert.equal(findNearestTimeIndex(ts, 0.72), 1);
  assert.equal(findNearestTimeIndex(ts, 0.78), 2);
  assert.equal(findNearestTimeIndex(ts, 9.0), 3);

  const csv = formatScopeCsv([0.1], [Math.PI], [2 * Math.PI], [1.5], true);
  const rows = csv.trim().split("\n");
  assert.equal(rows[0], "time_s,pos_deg,vel_rpm,torque_nm");
  assert.equal(rows[1], "0.1000,180.0000,60.0000,1.5000");
});
