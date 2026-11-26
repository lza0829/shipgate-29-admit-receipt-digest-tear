import React, { useEffect, useState } from 'react'
import { api } from '../api'

function shortDigest(d) {
  if (!d) return ''
  return d.length > 22 ? `${d.slice(0, 14)}…${d.slice(-6)}` : d
}

const surface_panel = true
export default function Overview() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const load = () => api('/总览').then(setData).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  if (err) return <div className="panel err">{err}</div>
  if (!data) return <div className="panel">加载中</div>
  const d = data.分布 || {}
  const pendingDigest = data.摘要待补 || []
  const activeDirty = data.在途缺摘要数 || 0
  const evStats = data.摘要证据?.统计 || {}
  const evGaps = data.摘要证据缺口 || []
  const activeGaps = data.在途证据缺口 || []
  const envSide = data.环境旁读 || []
  const bucket = data.摘要齐全入闸桶 ?? evStats.摘要齐全入闸桶 ?? 0
  const bucketDiff = data.入闸桶差额 ?? evStats.入闸桶差额 ?? 0
  const eventDiff = data.事件差额 ?? evStats.事件差额 ?? 0
  const evidenceOk = !!data.摘要证据通过
  return (
    <div className="panel">
      <h2>总览</h2>
      <div className="grid">
        {Object.entries(d).map(([k, v]) => (
          <div className="stat" key={k}><div className="n">{v}</div><div className="l">{k}</div></div>
        ))}
        <div className={`stat ${data.缺摘要待入闸数 ? 'stat-warn' : ''}`} data-testid="overview-missing-pending">
          <div className="n">{data.缺摘要待入闸数 || 0}</div><div className="l">缺摘要待入闸</div>
        </div>
        <div className={`stat ${activeDirty ? 'stat-bad' : ''}`} data-testid="overview-active-missing">
          <div className="n">{activeDirty}</div><div className="l">在途缺摘要(异常)</div>
        </div>
        <div className={`stat ${evidenceOk ? '' : 'stat-bad'}`} data-testid="overview-bucket">
          <div className="n">{bucket}</div><div className="l">摘要齐全入闸桶</div>
        </div>
        <div className={`stat ${bucketDiff ? 'stat-bad' : ''}`} data-testid="overview-bucket-diff">
          <div className="n">{bucketDiff}</div><div className="l">入闸桶差额(异常)</div>
        </div>
        <div className={`stat ${eventDiff ? 'stat-bad' : ''}`} data-testid="overview-event-diff">
          <div className="n">{eventDiff}</div><div className="l">入闸事件差额(异常)</div>
        </div>
      </div>

      <p
        className={evidenceOk ? 'ok-line' : 'warn-line'}
        role="status"
        data-testid="overview-evidence"
        data-ok={evidenceOk ? '1' : '0'}
      >
        摘要证据核验：{evidenceOk ? '通过（入闸成功可由 摘要∪事件∪桶∪审计 重放）' : `未通过 · 缺口 ${evGaps.length} 笔`}
        {' · '}入闸单 {evStats.入闸单数 ?? 0}
        {' · '}计桶 {bucket}
        {' · '}桶差额 {bucketDiff}
        {' · '}事件差额 {eventDiff}
      </p>

      {evGaps.length > 0 && (
        <div className="warn-line" role="alert" data-testid="overview-evidence-gaps">
          <strong>摘要证据缺口（不得计桶、不得陪绿）：</strong>
          {evGaps.map((e) => (
            <div key={`gap-${e.编号}`} data-testid={`overview-gap-${e.编号}`}>
              {e.发版单号} · {e.状态} · 摘要{e.摘要状态} · {(e.缺口文案 || e.缺口 || []).join('、')}
            </div>
          ))}
        </div>
      )}

      {activeGaps.length > 0 && (
        <p className="err" role="alert" data-testid="overview-active-gap">
          在途 {activeGaps.length} 笔证据不全：{activeGaps.map((r) => r.发版单号).join('、')}（入闸成功灯不得陪绿）
        </p>
      )}

      {pendingDigest.length > 0 && (
        <>
          <h2>摘要待补 · 缺摘要不可入闸</h2>
          <div className="table-wrap" data-testid="overview-digest-pending">
            <table>
              <thead><tr><th>发版单号</th><th>应用</th><th>目标版本</th><th>状态</th><th>摘要状态</th><th>告警</th></tr></thead>
              <tbody>
                {pendingDigest.map((r) => (
                  <tr key={`p-${r.编号}`} data-testid={`overview-pending-${r.编号}`}>
                    <td>{r.发版单号}</td><td>{r.应用}</td><td>{r.目标版本}</td><td>{r.状态}</td>
                    <td><span className="tag tag-warn">缺摘要</span></td>
                    <td className="cell-warn">{r.摘要告警 || '制品摘要为空，禁止入闸'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <h2>在途发版</h2>
      {activeDirty > 0 && (
        <p className="err" role="alert">存在 {activeDirty} 笔在途单缺摘要/摘要非法：不得视为制品齐全，晋升与对账应拦截。</p>
      )}
      <div className="table-wrap">
        <table>
          <thead><tr><th>发版单号</th><th>应用</th><th>目标版本</th><th>制品摘要</th><th>制品齐全</th><th>摘要探针</th><th>状态</th><th>当前环境</th><th>流水线</th></tr></thead>
          <tbody>
            {(data.在途 || []).map((r) => (
              <tr key={r.编号} data-testid={`overview-active-${r.编号}`} data-complete={r.制品齐全}>
                <td>{r.发版单号}</td><td>{r.应用}</td><td>{r.目标版本}</td>
                <td className="digest-cell">
                  {r.制品摘要 ? <code title={r.制品摘要}>{shortDigest(r.制品摘要)}</code> : <span className="digest-empty-text">（空）</span>}
                </td>
                <td>
                  {r.制品齐全
                    ? <span className="tag tag-ok">齐全</span>
                    : <span className="tag tag-bad" data-testid="overview-active-warning">缺摘要/非法</span>}
                </td>
                <td data-testid={`overview-active-probe-${r.编号}`} data-ok={r.证据齐全 ? '1' : '0'}>
                  {r.证据齐全
                    ? <span className="tag tag-ok">计桶</span>
                    : <span className="tag tag-bad" title={(r.证据缺口 || []).join('、')}>缺口{(r.证据缺口 || []).length}</span>}
                </td>
                <td>{r.状态}</td><td>{r.当前环境 || '-'}</td><td>{r.流水线}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2>各环境版本</h2>
      <div className="table-wrap">
        <table>
          <thead><tr><th>应用</th><th>环境</th><th>版本</th><th>更新时间</th></tr></thead>
          <tbody>
            {(data.环境版本 || []).map((v, i) => (
              <tr key={i}><td>{v.应用}</td><td>{v.环境}</td><td>{v.版本}</td><td>{v.更新时间}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>环境旁读 · 入闸证据</h2>
      <p className="hint-line">按当前环境看入闸证据：空摘要或缺入闸事件不得算「摘要齐全入闸」。</p>
      <div className="table-wrap" data-testid="overview-env-side">
        <table>
          <thead><tr><th>环境</th><th>入闸单数</th><th>摘要齐全入闸桶</th><th>证据缺口数</th><th>缺口单</th></tr></thead>
          <tbody>
            {envSide.map((e) => (
              <tr key={`env-${e.环境}`} data-testid={`overview-env-${e.环境}`}>
                <td>{e.环境}</td>
                <td>{e.入闸单数}</td>
                <td>{e.摘要齐全入闸桶}</td>
                <td>{e.缺口数 ? <span className="tag tag-bad">{e.缺口数}</span> : 0}</td>
                <td>{(e.发版单 || []).map((x) => x.发版单号).join('、') || '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><button type="button" className="secondary" onClick={load}>刷新</button></div>
    </div>
  )
}
