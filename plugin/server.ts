// graceful-compaction — proactive graceful-compaction trigger for OpenCode.
// On session idle (a turn boundary — never mid-turn) it projects context
// growth from the session's own token series:
//   proj = cur + lookahead * (avg(last-N deltas) + volatility * stdev) + buffer
// When proj >= usable window, it injects ONE prompt steering the agent to
// write a pre-compaction handoff and self-trigger compaction via
//   opencode api post /api/session/<sid>/compact
// The plugin NEVER compacts, mutates, or decides for the agent beyond that
// single injection. All tuning lives in graceful-compaction.json (see README) or the
// /graceful-compaction chat command.
import { homedir } from "node:os"
import { readFileSync, writeFileSync, mkdirSync } from "node:fs"
import { join } from "node:path"
import { Plugin } from "@opencode/plugin"
import { resolveConfig, projection, usableWindow } from "./math.js"

const CFG_PATH = process.env.OPENCODE_GRACEFUL_COMPACTION_CONFIG ?? join(homedir(), ".config", "opencode", "graceful-compaction.json")

const loadCfg = () => {
  try {
    return resolveConfig(JSON.parse(readFileSync(CFG_PATH, "utf8")))
  } catch {
    return resolveConfig({})
  }
}
const saveCfg = (cfg) => {
  mkdirSync(join(CFG_PATH, ".."), { recursive: true })
  writeFileSync(CFG_PATH, JSON.stringify(cfg, null, 2) + "\n")
}

const STEER = (sid: string, cur: number, proj: number, win: number) =>
  `[graceful-compaction trigger] Projected context ${Math.round(proj / 1000)}K tokens >= ` +
  `usable window ${Math.round(win / 1000)}K (now ${Math.round(cur / 1000)}K). At this ` +
  `checkpoint run the graceful-compaction-summary procedure: (1) bank every load-bearing ` +
  `fact/decision to its durable home; (2) write the session-tailored one-time ` +
  `onboarding handoff; (3) self-trigger graceful compaction: ` +
  `opencode api post /api/session/${sid}/compact ; (4) after compaction read the ` +
  `handoff once and verify recovery. If this is a bad boundary (mid-task), finish ` +
  `the checkpoint first or state why you defer — never compact mid-task.`

export default Plugin.define({
  id: "graceful-compaction",
  async setup(ctx) {
    let cfg = loadCfg()
    const fired = new Map<string, { at: number; atCtx: number }>()

    // ---- /graceful-compaction chat command: the dials from inside any session ----
    await ctx.command.transform((editor) => {
      editor.add({
        name: "graceful-compaction",
        description: "status | set buffer=<n>|buffer_mode=tokens|percent|buffer_percent=<n>|volatility=<x>|lookahead=<n>|min_ctx=<n>|enabled=true|false",
        execute: async ({ sessionID, prompt }) => {
          cfg = loadCfg()
          const arg = String(prompt?.text ?? "").trim()
          let reply: string
          const KNOWN = ["buffer", "buffer_mode", "buffer_percent", "volatility", "lookahead", "min_ctx", "horizon_turns", "window_margin", "default_window", "rearm_hours", "enabled"]
          if (arg === "" || arg.startsWith("status")) {
            const p = await seriesFor(ctx, sessionID)
            const proj = p ? projection(p.series, cfg, p.win) : null
            reply = `[graceful-compaction] cfg=${CFG_PATH} enabled=${cfg.enabled} buffer=${cfg.buffer} (${cfg.buffer_mode}${cfg.buffer_mode === "percent" ? " " + cfg.buffer_percent + "%" : ""}) volatility=${cfg.volatility} lookahead=${cfg.lookahead} horizon=${cfg.horizon_turns}` +
              (proj?.ready ? ` | this session: cur=${Math.round(proj.cur / 1000)}K avg=${Math.round(proj.avg / 1000)}K sd=${Math.round(proj.sd / 1000)}K proj=${Math.round(proj.proj / 1000)}K window=${Math.round(p!.win / 1000)}K fire=${proj.proj >= p!.win}` : " | this session: too small/young to project")
          } else if (arg.startsWith("set ")) {
            const patch: Record<string, unknown> = {}
            for (const kv of arg.slice(4).split(/\s+/)) {
              const [k, v] = kv.split("=")
              if (!KNOWN.includes(k)) continue
              patch[k] = k === "enabled" ? v !== "false" : k === "buffer_mode" ? v : Number(v)
            }
            saveCfg({ ...cfg, ...patch })
            cfg = loadCfg()
            reply = `[graceful-compaction] applied ${JSON.stringify(patch)}; now: buffer=${cfg.buffer}(${cfg.buffer_mode}) volatility=${cfg.volatility} lookahead=${cfg.lookahead}`
          } else {
            reply = `[graceful-compaction] usage: /graceful-compaction status | /graceful-compaction set buffer=6000 volatility=1.5 lookahead=2`
          }
          await ctx.session.prompt({ sessionID, text: reply, delivery: "queue" } as any)
        },
      })
    })

    async function seriesFor(c: any, sid: string) {
      const msgs: any[] = (await (c.session as any).context({ sessionID: sid })) as any
      const list = Array.isArray(msgs) ? msgs : msgs?.data ?? []
      const series: number[] = []
      let modelID = ""
      let limitCtx = 0
      for (const m of list) {
        const info = m?.info ?? m
        if (String(info?.role ?? info?.type ?? "") !== "assistant") continue
        if (!modelID && info?.model?.id) modelID = String(info.model.id)
        if (!limitCtx && info?.model?.limit?.context) limitCtx = Number(info.model.limit.context)
        const t = info?.tokens ?? {}
        series.push((t.input ?? 0) + ((t.cache ?? {}).read ?? 0))
      }
      const cfgNow = loadCfg()
      return { series, win: usableWindow(modelID, limitCtx, cfgNow) }
    }

    const controller = new AbortController()
    void (async () => {
      // unfiltered subscribe + name filter: if the idle event type name ever
      // shifts, we still fire instead of silently never running
      for await (const ev of ctx.event.subscribe({ signal: controller.signal })) {
        if (!String((ev as any).type ?? "").includes("idle")) continue
        const sid = String((ev as any).sessionID ?? (ev as any).properties?.sessionID ?? "")
        if (!sid) continue
        try {
          cfg = loadCfg() // hot-tuned: file edits take effect immediately
          if (!cfg.enabled) continue
          const { series, win } = await seriesFor(ctx, sid)
          const p = projection(series, cfg, win)
          if (!p.ready) continue
          const st = fired.get(sid)
          const rearm = !st || Date.now() - st.at > cfg.rearm_hours * 3600_000 || p.cur < st.atCtx * 0.5
          if (p.proj >= win && rearm) {
            fired.set(sid, { at: Date.now(), atCtx: p.cur })
            if (fired.size > 500) fired.clear()
            await (ctx.session as any).prompt({ sessionID: sid, text: STEER(sid, p.cur, p.proj, win) })
          }
        } catch {
          // measuring must never break the host; failure surfaces in review
          // as a missing graceful-compaction count, not a crash
        }
      }
    })()

    return () => controller.abort()
  },
})
