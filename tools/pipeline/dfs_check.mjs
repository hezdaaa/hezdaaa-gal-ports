// 全选项 DFS：验证每条选择路径都以 end 结束，且不会回到选择页/重复页。
// 用法：node dfs_check.mjs <项目根目录> [剧本_合并目录]
//   例：node dfs_check.mjs E:/HP/Documents/1/gal/重制/llj
// 不传参时默认用作者环境的 重制/llj 与 重制/llj_work/out/剧本_合并
import fs from 'fs'
import path from 'path'
import { pathToFileURL } from 'url'

const ROOT = process.argv[2] || 'E:/HP/Documents/1/gal/重制/llj'
const WORK = path.join(path.dirname(ROOT), path.basename(ROOT) + '_work')
const MERGED = process.argv[3] || path.join(WORK, 'out', '剧本_合并')

const { default: createBranchConfig } = await import(
  pathToFileURL(path.join(ROOT, 'src/pages/detail/branchConfig.js')).href)
const cfg = createBranchConfig()

const pages = {}
for (const f of fs.readdirSync(MERGED)) {
  if (/^scriptData\d+\.txt$/.test(f)) {
    Object.assign(pages, JSON.parse(fs.readFileSync(path.join(MERGED, f), 'utf8')))
  }
}
const total = Object.keys(pages).length

// 从 hiddenPages 的源码里找出真正被读取的选项页（其余选项不影响路由）
const relevant = new Set()
for (const fn of Object.values(cfg.hiddenPages)) {
  fn(new Proxy({}, {
    get(_, k) {
      if (typeof k === 'string' && /^\d+$/.test(k)) relevant.add(k)
      return 0
    }
  }))
}
const relevantList = [...relevant].sort((a, b) => a - b)
const sig = (choices) => relevantList.map((p) => `${p}=${choices[p] ?? ''}`).join(',')

const memo = new Map()          // page|sig -> 'OK' | 'MISSING' | 'LOOP'
let states = 0
const MAX_STATES = 20000000
let choiceCount = 0

function walk(start, choices, visitedPages, visitedChoices, depth) {
  let p = start
  let steps = 0
  while (true) {
    if (++steps > 300000) return `LOOP_STEPS@${p}`
    if (++states > MAX_STATES) return 'STATE_LIMIT'
    const endText = cfg.end[p]
    if (endText) return 'OK'
    if (!(p in pages)) return `MISSING@${p}`
    if (visitedPages.has(p)) return `LOOP_PAGE@${p}`

    const key = p + '|' + sig(choices)
    const known = memo.get(key)
    if (known === 'OK') return 'OK'
    if (known === 'MISSING') return `MISSING@${p}`
    if (known === 'LOOP') return `LOOP_MEMO@${p}`

    visitedPages.add(p)
    const page = pages[p]
    if (page.co) {
      choiceCount++
      let options = 0
      for (let i = 1; i <= 5; i++) if (page['c' + i]) options++
      for (let i = 1; i <= options; i++) {
        const t = Number(page['c' + i + 't'])
        if (!Number.isFinite(t)) return `BAD_CHOICE@${p}#${i}`
        const ck = p + '#' + i
        if (visitedChoices.has(ck)) return `LOOP_CHOICE@${p}#${i}`
        const ch = { ...choices, [p]: i }
        const vc = new Set(visitedChoices); vc.add(ck)
        const r = walk(t, ch, new Set(visitedPages), vc, depth + 1)
        if (r !== 'OK') return r
      }
      memo.set(key, 'OK')
      return 'OK'
    }

    let nxt
    if (cfg.hiddenPages[p]) nxt = Number(cfg.hiddenPages[p](choices))
    else if (cfg.noNextPages[p]) nxt = Number(cfg.noNextPages[p])
    else nxt = p + 1
    if (!Number.isFinite(nxt)) return `BAD_TARGET@${p}`
    p = nxt
  }
}

const t0 = Date.now()
const result = walk(1, {}, new Set(), new Set(), 0)
console.log('pages', total, 'relevant choice pages', relevantList.length)
console.log('result', result, 'states', states, 'choice visits', choiceCount,
            'ms', Date.now() - t0)
