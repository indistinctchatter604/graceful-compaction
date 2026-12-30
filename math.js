// graceful-compaction — pure projection math + config resolution.
// Unit-tested with `node --test` (no deps). The plugin (server.ts) is a thin
// shell over these functions; tune the numbers, not the code.

export const DEFAULTS = {
  // ---- the three dials (see README) ----
  buffer: 4096,            // slack added to every projection
  buffer_mode: "tokens",   // "tokens" | "percent" (percent of usable window)
  buffer_percent: 2,       // used when buffer_mode = "percent"
  volatility: 1.0,         // multiplier on the stdev of recent growth
  lookahead: 1.0,          // turns ahead to project growth (when you get told)
  // ---- safety dials ----
  min_ctx: 8000,           // sessions below this current ctx never fire
  horizon_turns: 5,        // how many per-turn deltas feed avg/volatility
  window_margin: 16384,    // subtracted from model context limit if used
  window_overrides: {},    // { "<modelID>": <usableWindowTokens> }
  default_window: 245760,  // last-resort usable window
  rearm_hours: 10,         // max nag interval per session per compaction cycle
  onboard: true,           // inject the two-query post-compaction recovery steer (independent kill switch)
  enabled: true,
}

const clamp = (v, lo, hi, dflt) =>
  typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi ? v : dflt

export function resolveConfig(raw) {
  const c = { ...DEFAULTS, ...(raw && typeof raw === "object" ? raw : {}) }
  c.buffer = clamp(c.buffer, 0, 1_000_000, DEFAULTS.buffer)
  c.buffer_mode = c.buffer_mode === "percent" ? "percent" : "tokens"
  c.buffer_percent = clamp(c.buffer_percent, 0, 50, DEFAULTS.buffer_percent)
  c.volatility = clamp(c.volatility, 0, 10, DEFAULTS.volatility)
  c.lookahead = clamp(c.lookahead, 0, 10, DEFAULTS.lookahead)
  c.min_ctx = clamp(c.min_ctx, 0, 1_000_000, DEFAULTS.min_ctx)
  c.horizon_turns = clamp(Math.round(c.horizon_turns), 2, 20, DEFAULTS.horizon_turns)
  c.window_margin = clamp(c.window_margin, 0, 131_072, DEFAULTS.window_margin)
  c.default_window = clamp(c.default_window, 32_768, 4_000_000, DEFAULTS.default_window)
  c.rearm_hours = clamp(c.rearm_hours, 0.25, 720, DEFAULTS.rearm_hours)
  c.enabled = c.enabled !== false
  c.index_guard = c.index_guard !== false // index append+audit at idle (independent kill switch)
  c.onboard = c.onboard !== false // post-compaction two-query steer (independent kill switch)
  if (typeof c.window_overrides !== "object" || c.window_overrides === null)
    c.window_overrides = {}
  return c
}

export function usableWindow(modelID, limitCtx, cfg) {
  if (cfg.window_overrides[modelID] > 0) return cfg.window_overrides[modelID]
  if (limitCtx > 0) return limitCtx - cfg.window_margin
  return cfg.default_window
}

// series: per-assistant-turn context size (prompt tokens) in order, oldest->newest.
// Returns { ready, cur, avg, sd, buffer, proj, growth } — proj is where the
// context is expected to stand `lookahead` turns from now.
export function projection(series, cfg, win) {
  if (!Array.isArray(series) || series.length < cfg.horizon_turns + 1)
    return { ready: false }
  const cur = series[series.length - 1]
  if (cur < cfg.min_ctx) return { ready: false }
  const deltas = []
  for (let i = Math.max(1, series.length - cfg.horizon_turns); i < series.length; i++)
    deltas.push(Math.max(0, series[i] - series[i - 1]))
  const avg = deltas.reduce((a, b) => a + b, 0) / deltas.length
  const sd = Math.sqrt(deltas.reduce((a, b) => a + (b - avg) ** 2, 0) / deltas.length)
  const growth = avg + cfg.volatility * sd
  const buffer = cfg.buffer_mode === "percent"
    ? Math.round((cfg.buffer_percent / 100) * win)
    : cfg.buffer
  const proj = cur + cfg.lookahead * growth + buffer
  return { ready: true, cur, avg, sd, growth, buffer, proj }
}
