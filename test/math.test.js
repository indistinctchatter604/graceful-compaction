import { test } from "node:test"
import assert from "node:assert/strict"
import { DEFAULTS, resolveConfig, projection, usableWindow } from "../math.js"

const cfg = resolveConfig({ horizon_turns: 5, min_ctx: 0 })

test("flat growth: proj = cur + lookahead*avg + buffer", () => {
  const s = [10_000, 20_000, 30_000, 40_000, 50_000, 60_000]
  const p = projection(s, cfg, 100_000)
  assert.equal(p.ready, true)
  assert.equal(p.avg, 10_000)
  assert.equal(p.sd, 0)
  assert.equal(p.proj, 60_000 + 1.0 * 10_000 + 4096)
})

test("lookahead multiplies the growth term", () => {
  const s = [10_000, 20_000, 30_000, 40_000, 50_000, 60_000]
  const p2 = projection(s, resolveConfig({ lookahead: 2, min_ctx: 0 }), 100_000)
  assert.equal(p2.proj, 60_000 + 2 * 10_000 + 4096)
})

test("volatility weights only the stdev", () => {
  const s = [10_000, 40_000, 10_000, 40_000, 10_000, 40_000]
  const p0 = projection(s, resolveConfig({ volatility: 0, min_ctx: 0 }), 100_000)
  const p3 = projection(s, resolveConfig({ volatility: 3, min_ctx: 0 }), 100_000)
  assert.ok(p0.sd > 0)
  assert.equal(p3.proj - p0.proj, 3 * p0.sd)
})

test("buffer percent toggle is a share of the window", () => {
  const s = [10_000, 20_000, 30_000, 40_000, 50_000, 60_000]
  const p = projection(s, resolveConfig({ buffer_mode: "percent", buffer_percent: 2, min_ctx: 0 }), 100_000)
  assert.equal(p.buffer, 2000)
})

test("short series and tiny sessions are not ready", () => {
  assert.equal(projection([1, 2], cfg, 100_000).ready, false)
  const tiny = projection([100, 200, 300, 400, 500, 600], resolveConfig({ min_ctx: 8000 }), 100_000)
  assert.equal(tiny.ready, false)
})

test("negative deltas clamp to zero (compaction drops don't subsidize growth)", () => {
  const s = [50_000, 10_000, 10_000, 10_000, 10_000, 12_000]
  const p = projection(s, cfg, 100_000)
  assert.equal(p.avg >= 0, true)
})

test("config clamps garbage to defaults", () => {
  const bad = resolveConfig({ buffer: NaN, volatility: -5, lookahead: "x", buffer_mode: "bogus", rearm_hours: 9999 })
  assert.equal(bad.buffer, DEFAULTS.buffer)
  assert.equal(bad.volatility, DEFAULTS.volatility)
  assert.equal(bad.lookahead, DEFAULTS.lookahead)
  assert.equal(bad.buffer_mode, "tokens")
  assert.ok(bad.rearm_hours <= 720)
})

test("window: override wins, then model limit minus margin, then default", () => {
  const c = resolveConfig({ window_overrides: { "m-a": 111_000 }, window_margin: 16_384 })
  assert.equal(usableWindow("m-a", 262_144, c), 111_000)
  assert.equal(usableWindow("m-b", 131_072, c), 131_072 - 16_384)
  assert.equal(usableWindow("m-c", 0, c), DEFAULTS.default_window)
})
