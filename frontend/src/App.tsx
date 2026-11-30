import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'

type Section = { id: string; start_ms: number; end_ms: number; revision: number }
type Candidate = { id: string; start_ms: number; end_ms: number; activity_score: number }
type Source = { platform: string; video_id: string; canonical_url: string }
type Metadata = { title: string; duration_ms: number; heights: number[]; has_audio: boolean; audio_only: boolean }
type Session = { id: string; source: Source; status: string; revision: number; reset_error?: string | null; metadata: Metadata | null; sections: Section[]; candidates: Candidate[]; analyzed_ms: number; analysis_job_id: string | null; inspection_job_id: string | null }
type JobProgress = { stage: string; percent?: number; downloaded_bytes?: number; speed_bps?: number | null; encoded_ms?: number; analyzed_ms?: number; duration_ms?: number; speed?: string | null }
type ExportTimings = { total: number }
type Job = { id: string; state: string; kind: string; queue_ms?: number | null; progress?: JobProgress | null; result?: { path?: string; filename?: string; bytes?: number; timings_ms?: ExportTimings }; error?: { message: string } }
type ExportCapacity = { work_free_bytes: number; work_required_bytes: number; output_free_bytes: number; output_required_bytes: number; enough_space: boolean }
type IconName = 'home' | 'jobs' | 'settings' | 'info' | 'search' | 'edit' | 'trash' | 'plus' | 'download' | 'external' | 'check' | 'clock' | 'arrow' | 'close'

const paths: Record<IconName, string> = {
  home: 'm3 10 9-7 9 7v10H3z M9 21v-7h6v7',
  jobs: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M19 5l-2 2M7 17l-2 2',
  info: 'M12 11v5M12 8h.01M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18',
  search: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13m5 11.5L21 21',
  edit: 'm14 5 5 5M4 20l4.5-1 11-11a2.1 2.1 0 0 0-3-3l-11 11z',
  trash: 'M4 7h16M9 7V4h6v3M7 7l1 13h8l1-13M10 11v6M14 11v6',
  plus: 'M12 4v16M4 12h16',
  download: 'M12 3v12m0 0 4-4m-4 4-4-4M4 18v3h16v-3',
  external: 'M13 4h7v7M20 4l-9 9M19 14v5H5V6h5',
  check: 'm4 12 5 5L20 6',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7v5l3 2',
  arrow: 'M4 12h16m0 0-5-5m5 5-5 5',
  close: 'M5 5l14 14M19 5 5 19',
}

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>
}

function Panel({ id, step, title, aside, children }: { id: string; step: number; title: string; aside?: ReactNode; children: ReactNode }) {
  return <section className="panel" id={id} aria-labelledby={id + '-title'}><div className="panel-header"><div className="panel-title"><span className="step">{step}</span><h2 id={id + '-title'}>{title}</h2></div>{aside}</div>{children}</section>
}

const fragmentToken = new URLSearchParams(location.hash.slice(1)).get('token')
if (fragmentToken) { sessionStorage.setItem('streamscout-token', fragmentToken); history.replaceState(null, '', location.pathname) }
let token = sessionStorage.getItem('streamscout-token') || ''

async function api<T>(path: string, method = 'GET', body?: object): Promise<T> {
  const request = () => fetch('/api/v1' + path, { method, headers: { Authorization: 'Bearer ' + token, ...(body ? { 'Content-Type': 'application/json' } : {}), ...(method === 'POST' ? { 'Idempotency-Key': crypto.randomUUID() } : {}) }, body: body ? JSON.stringify(body) : undefined })
  let response = await request()
  if (response.status === 401) {
    const bootstrap = await fetch('/api/v1/bootstrap', { headers: { 'X-StreamScout-Client': '1' }, cache: 'no-store' })
    if (!bootstrap.ok) throw new Error('Local access setup failed')
    token = (await bootstrap.json() as { token: string }).token
    sessionStorage.setItem('streamscout-token', token)
    response = await request()
  }
  const raw = await response.text()
  let data: { message?: string; code?: string } & T
  try { data = raw ? JSON.parse(raw) : {} as typeof data }
  catch { throw new Error('The local service returned an unreadable response (HTTP ' + response.status + ').') }
  if (!response.ok) throw new Error(data.message || data.code || 'HTTP ' + response.status)
  return data
}

const display = (ms: number) => { const seconds = Math.floor(ms / 1000); return [Math.floor(seconds / 3600), Math.floor(seconds % 3600 / 60), seconds % 60].map(value => String(value).padStart(2, '0')).join(':') }
function editTime(ms: number) {
  const remainder = ms % 1000
  return display(ms) + (remainder ? '.' + String(remainder).padStart(3, '0') : '')
}

function parse(value: string) {
  const match = /^(\d+):([0-5]?\d):([0-5]?\d)(?:\.(\d{1,3}))?$/.exec(value.trim())
  if (!match) throw new Error('Enter HH:MM:SS or HH:MM:SS.mmm')
  const [, hours, minutes, seconds, fraction = ''] = match
  const milliseconds = ((Number(hours) * 60 + Number(minutes)) * 60 + Number(seconds)) * 1000
    + Number(fraction.padEnd(3, '0'))
  if (!Number.isSafeInteger(milliseconds)) throw new Error('Time is out of range')
  return milliseconds
}
const bytes = (value: number) => value >= 1024 ** 3 ? (value / 1024 ** 3).toFixed(2) + ' GB' : (value / 1024 ** 2).toFixed(1) + ' MB'
const gib = (value: number) => (value / 1024 ** 3).toFixed(2) + ' GiB'
const elapsed = (value: number) => (value / 1000).toFixed(1) + 's'

function coveredMs(candidates: Candidate[]) {
  let total = 0, lastEnd = 0
  for (const candidate of [...candidates].sort((a, b) => a.start_ms - b.start_ms)) {
    total += Math.max(0, candidate.end_ms - Math.max(candidate.start_ms, lastEnd))
    lastEnd = Math.max(lastEnd, candidate.end_ms)
  }
  return total
}

function stage(job: Job) {
  if (job.state === 'queued') return 'Waiting in queue'
  if (job.state === 'cancelling') return 'Cancelling'
  if (job.state !== 'running') return job.state.charAt(0).toUpperCase() + job.state.slice(1)
  if (job.progress?.stage === 'downloading') return job.kind === 'analysis' ? 'Retrieving audio' : 'Retrieving video'
  if (job.progress?.stage === 'decoding') return 'Measuring audio activity'
  if (job.progress?.stage === 'encoding') return 'Encoding MP4'
  if (job.progress?.stage === 'validating') return 'Checking MP4'
  if (job.progress?.stage === 'publishing') return 'Saving MP4'
  return job.kind === 'inspect' ? 'Inspecting source' : 'Starting'
}

function jobDetail(job: Job) {
  const progress = job.progress
  if (job.error) return job.error.message
  if (job.state === 'queued') return 'Starts when the active job finishes.'
  if (progress?.stage === 'downloading') return bytes(progress.downloaded_bytes || 0) + ' in temporary files · ' + ((progress.speed_bps || 0) / 1024 ** 2).toFixed(2) + ' MB/s file growth'
  if (progress?.stage === 'decoding') return 'Measured ' + display(progress.analyzed_ms || 0) + ' of ' + display(progress.duration_ms || 0)
  if (progress?.stage === 'encoding') return 'Encoded ' + display(progress.encoded_ms || 0) + ' of ' + display(progress.duration_ms || 0) + (progress.speed ? ' · ' + progress.speed : '')
  if (job.state === 'succeeded' && job.result?.path) return 'Saved to ' + job.result.path
  if (job.state === 'cancelled') return 'This job was cancelled.'
  return job.state === 'running' ? 'Working on this job…' : ''
}

function JobRow({ job, title, busy, onCancel, onDownload }: { job: Job; title: string; busy: boolean; onCancel: () => void; onDownload: () => void }) {
  const active = ['queued', 'running', 'cancelling'].includes(job.state)
  const percent = job.progress?.percent
  return <div className="job-row" role="row">
    <div className="job-status" role="cell"><span className={'job-dot state-' + job.state} /><div><strong>{stage(job)}</strong><small>{job.kind}</small></div></div>
    <div className="job-task" role="cell"><strong>{job.kind === 'export' ? 'MP4 export' : job.kind === 'analysis' ? 'Audio analysis' : 'Source inspection'}</strong><small title={title}>{title}</small></div>
    <div className="job-progress-cell" role="cell">{active ? <progress max={100} {...(percent === undefined ? {} : { value: percent })} aria-label={job.kind + ' progress'} /> : <div className={'job-track state-' + job.state}><span /></div>}<small>{jobDetail(job)}</small>{job.kind === 'export' && job.state === 'succeeded' && job.result?.timings_ms && <small>Total time: {elapsed(job.result.timings_ms.total)}{job.queue_ms == null ? '' : ' · Waited ' + elapsed(job.queue_ms)}</small>}</div>
    <div className="job-actions" role="cell">{['queued', 'running'].includes(job.state) && <button type="button" className="button button-quiet" disabled={busy} onClick={onCancel}>Cancel</button>}{job.kind === 'export' && job.state === 'succeeded' && <button type="button" className="button button-small" disabled={busy} onClick={onDownload}><Icon name="download" size={14} />Download</button>}</div>
  </div>
}

export function App() {
  const [url, setUrl] = useState('')
  const [session, setSession] = useState<Session | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [start, setStart] = useState('00:00:00')
  const [end, setEnd] = useState('00:01:00')
  const [height, setHeight] = useState('best')
  const [encodeProfile, setEncodeProfile] = useState('faster')
  const [message, setMessage] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const mutation = useRef({ active: false, generation: 0 })
  const [authorized, setAuthorized] = useState(false)
  const [capacities, setCapacities] = useState<Record<string, ExportCapacity>>({})
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editStart, setEditStart] = useState('')
  const [editEnd, setEditEnd] = useState('')
  const [exportSectionId, setExportSectionId] = useState('')
  const [activeNav, setActiveNav] = useState('home')

  useEffect(() => {
    let active = true
    fetch('/api/v1/bootstrap', { headers: { 'X-StreamScout-Client': '1' }, cache: 'no-store' })
      .then(async response => { if (!response.ok) throw new Error('Local access setup failed'); return response.json() as Promise<{ token: string }> })
      .then(value => { if (active) { token = value.token; sessionStorage.setItem('streamscout-token', token); setAuthorized(true); setMessage('') } })
      .catch(error => { if (active) setMessage(String(error)) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!authorized) return
    let alive = true
    let timer: ReturnType<typeof setTimeout>
    const refresh = async () => {
      const generation = mutation.current.generation
      try {
        if (mutation.current.active) return
        const [current, updated] = await Promise.all([api<Session | null>('/session'), api<Job[]>('/jobs')])
        if (alive && generation === mutation.current.generation) {
          setSession(current)
          setJobs(updated)
        }
      } catch (error) { if (alive) setMessage(String(error)) }
      finally { if (alive) timer = setTimeout(refresh, 2000) }
    }
    void refresh()
    return () => { alive = false; clearTimeout(timer) }
  }, [authorized])

  const capacityKey = session?.sections.map(section => section.id + ':' + section.start_ms + ':' + section.end_ms).join('|') || ''
  useEffect(() => {
    if (!authorized || !session?.metadata || !session.sections.length) { setCapacities({}); return }
    let active = true
    const suffix = height === 'best' ? '' : '?height=' + height
    void Promise.all(session.sections.map(async section => [section.id, await api<ExportCapacity>('/sessions/' + session.id + '/sections/' + section.id + '/export-capacity' + suffix)] as const))
      .then(entries => { if (active) setCapacities(Object.fromEntries(entries)) })
      .catch(() => { if (active) setCapacities({}) })
    return () => { active = false }
  // Section identity and ranges, rather than the polling object, control refresh.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authorized, session?.id, capacityKey, height])

  useEffect(() => {
    if (!session?.sections.some(section => section.id === exportSectionId)) setExportSectionId(session?.sections[0]?.id || '')
  }, [session?.sections, exportSectionId])

  async function act(work: () => Promise<void>) {
    if (mutation.current.active) return
    mutation.current.active = true
    mutation.current.generation += 1
    setBusy(true); setMessage(''); setNotice('')
    try { await work() } catch (error) { setMessage(error instanceof Error ? error.message : String(error)) }
    finally { mutation.current.active = false; setBusy(false) }
  }

  async function queue(path: string, kind: string, body: object) {
    const result = await api<{ job_id: string; state: string; reused?: boolean }>(path, 'POST', body)
    setJobs(previous => previous.some(job => job.id === result.job_id) ? previous : [...previous, { id: result.job_id, kind, state: result.state }])
    if (result.reused) setNotice(result.state === 'succeeded' ? 'This range is already saved. Find its MP4 in Jobs.' : 'This range is already queued or exporting in Jobs.')
  }

  async function addRange(startMs: number, endMs: number) {
    if (!session) return
    const section = await api<Section>('/sessions/' + session.id + '/sections', 'POST', { start_ms: startMs, end_ms: endMs, selected: true })
    setExportSectionId(section.id)
    setSession(await api('/sessions/' + session.id))
  }

  async function downloadMp4(job: Job) {
    const ticket = await api<{ filename: string; download_url: string }>('/jobs/' + job.id + '/download-ticket', 'POST', {})
    const link = document.createElement('a')
    link.href = ticket.download_url
    link.download = ticket.filename || job.result?.filename || 'streamscout-section.mp4'
    link.rel = 'noopener'
    link.referrerPolicy = 'no-referrer'
    link.hidden = true
    document.body.appendChild(link)
    try { link.click() } finally { link.remove() }
    setNotice('Browser download requested. This makes an extra copy in your browser’s download location.')
  }

  function beginEdit(section: Section) {
    setEditingId(section.id)
    setEditStart(editTime(section.start_ms))
    setEditEnd(editTime(section.end_ms))
  }

  async function saveEdit(section: Section) {
    if (!session) return
    await api('/sessions/' + session.id + '/sections/' + section.id, 'PATCH', { expected_revision: section.revision, start_ms: parse(editStart), end_ms: parse(editEnd) })
    setSession(await api('/sessions/' + session.id))
    setEditingId(null)
  }

  const metadata = session?.metadata
  const analysisJob = jobs.find(job => job.id === session?.analysis_job_id)
  const analysisActive = Boolean(analysisJob && ['queued', 'running', 'cancelling'].includes(analysisJob.state))
  const analysisPercent = analysisJob?.progress?.stage === 'decoding' ? analysisJob.progress.percent : undefined
  const exportSection = session?.sections.find(section => section.id === exportSectionId) || session?.sections[0]
  const exportCapacity = exportSection ? capacities[exportSection.id] : undefined
  const platformName = session?.source.platform === 'twitch' ? 'Twitch' : 'YouTube'
  const inspectionJob = jobs.find(job => job.id === session?.inspection_job_id)
  const sourceTitle = metadata?.title || session?.source.video_id || 'Recording'

  return <div className="app-shell" id="home">
    <aside className="sidebar">
      <a className="sidebar-brand" href="#home" onClick={() => setActiveNav('home')} aria-label="StreamScout home"><span className="brand-mark"><span /></span><span><strong>StreamScout</strong><small>Find. Select. Export.</small></span></a>
      <nav className="sidebar-nav" aria-label="Main navigation">
        {([['home', 'Home'], ['jobs', 'Jobs'], ['settings', 'Settings'], ['info', 'About']] as const).map(([icon, label]) => { const target = icon === 'settings' ? 'export-settings' : icon === 'info' ? 'about' : icon; return <a key={label} className={activeNav === target ? 'active' : ''} href={'#' + target} onClick={() => setActiveNav(target)}><Icon name={icon} />{label}</a> })}
      </nav>
      <div className="sidebar-bottom"><span className={'status-dot' + (authorized ? '' : ' pending')} />{authorized ? 'Local app ready' : 'Connecting…'}<small>StreamScout prototype</small></div>
    </aside>

    <main className="workspace">
      <header className="hero"><div className="hero-identity"><span className="brand-mark hero-mark"><span /></span><div><h1>StreamScout</h1><p>Find active moments and save the footage you choose.</p></div></div><div className="local-badge"><Icon name="check" size={16} /> Local app · No account required</div></header>
      {message && <div className="banner banner-error" role="alert"><Icon name="info" /><span>{message}</span><button type="button" className="icon-button" aria-label="Dismiss error" onClick={() => setMessage('')}><Icon name="close" size={16} /></button></div>}
      {notice && <div className="banner banner-notice" role="status"><Icon name="check" /><span>{notice}</span><button type="button" className="icon-button" aria-label="Dismiss notice" onClick={() => setNotice('')}><Icon name="close" size={16} /></button></div>}

      <div className="dashboard-grid">
        <div className="dashboard-column">
          <Panel id="inspect" step={1} title="Inspect a Recording">
            <p className="panel-subtitle">Paste a public YouTube or Twitch VOD URL to get started.</p>
            <form className="inspect-form" onSubmit={event => { event.preventDefault(); if (!session) void act(() => queue('/sessions', 'inspect', { source_url: url })) }}>
              <label className="sr-only" htmlFor="source-url">Public YouTube or Twitch VOD URL</label>
              <input id="source-url" type="url" value={session?.source.canonical_url || url} onChange={event => setUrl(event.target.value)} placeholder="https://www.youtube.com/watch?v=…" readOnly={Boolean(session)} required />
              <button className="button button-primary" disabled={busy || !authorized || Boolean(session)}><Icon name="search" size={16} />Inspect</button>
            </form>
            {session && <p className="input-hint">One source per session. Use New session to inspect another.</p>}
          </Panel>

          <Panel id="source" step={2} title="Source Overview" aside={session && <button type="button" className="text-button" disabled={busy || (session.status === 'closing' && !session.reset_error)} onClick={() => void act(async () => { if (session.status === 'closing' || confirm('Discard the current session and unfinished jobs? Completed MP4s remain saved.')) { await api('/sessions/' + session.id + '/reset', 'POST', { expected_revision: session.revision, discard_confirmed: true }); setNotice('Resetting this session. Completed MP4s remain saved.') } })}>{session.status === 'closing' ? session.reset_error ? 'Retry reset' : 'Resetting…' : 'New session'}</button>}>
            {!session ? <div className="empty-state"><span className="empty-icon"><Icon name="external" size={24} /></span><div><strong>No recording inspected yet</strong><p>Enter a URL above to see source details and available actions.</p></div></div> : <div className="source-layout">
              <a className="source-art" href={session.source.canonical_url} target="_blank" rel="noopener noreferrer" aria-label={'Open ' + platformName + ' source in a new tab'}><span className="source-art-orb" aria-hidden="true" /><span className="source-art-play" aria-hidden="true"><span /></span><span className="source-art-platform">{platformName}</span></a>
              <div className="source-details"><h3>{metadata?.title || (session.status === 'failed' ? 'Inspection failed' : 'Inspecting recording…')}</h3><div className="source-meta"><span><Icon name="clock" size={15} />{metadata ? display(metadata.duration_ms) : inspectionJob ? stage(inspectionJob) : 'Loading'}</span><span className="platform-tag">{platformName}</span>{metadata && <span>{metadata.heights.length ? metadata.heights.map(value => value + 'p').join(', ') : 'No resolution list'}</span>}</div><div className="source-foot"><span className={'availability' + (metadata?.has_audio ? ' available' : '')}><Icon name={metadata?.has_audio ? 'check' : 'info'} size={14} />{metadata ? metadata.has_audio ? 'Audio analysis available' : 'No audio track · manual ranges only' : session.status === 'failed' ? 'Check the inspection job below' : 'Retrieving source details'}</span><a href={session.source.canonical_url} target="_blank" rel="noopener noreferrer" className="source-link">Open source <Icon name="external" size={14} /></a></div></div>
            </div>}
            {session?.reset_error && <p className="inline-error" role="alert">{session.reset_error}</p>}
          </Panel>

          <Panel id="analysis" step={3} title="Analysis">
            <div className="analysis-content"><div className={'analysis-ring' + (analysisActive && analysisPercent === undefined ? ' ring-indeterminate' : '')} style={{ '--ring-progress': (analysisPercent ?? (analysisJob?.state === 'succeeded' ? 100 : 0)) + '%' } as CSSProperties} aria-hidden="true"><span><Icon name="jobs" size={21} /></span></div><div className="analysis-copy"><h3>{!session ? 'Ready when you are' : !metadata ? 'Waiting for source inspection' : !metadata.has_audio ? 'Audio analysis unavailable' : analysisActive ? stage(analysisJob!) : analysisJob?.state === 'failed' ? 'Analysis failed' : analysisJob?.state === 'succeeded' ? 'Analysis complete' : 'Find active moments'}</h3><p>{!session ? 'Inspect a recording to begin.' : !metadata ? 'Source details will appear here when inspection finishes.' : !metadata.has_audio ? 'This source has no audio track. You can still add a manual range.' : analysisActive ? 'Recommendations appear after the full audio pass finishes.' : analysisJob ? 'Measured ' + display(session.analyzed_ms) + ' of ' + display(metadata.duration_ms) + '.' : 'Analyze audio to generate range recommendations.'}</p>{analysisActive && <progress className="analysis-progress" max={100} {...(analysisPercent === undefined ? {} : { value: analysisPercent })} aria-label="Audio analysis progress" />}{analysisJob?.state === 'failed' && <small>See the job error below or add a range manually.</small>}</div></div>
            {metadata && session?.status !== 'closing' && <div className="analysis-footer"><button type="button" className="button button-secondary" disabled={busy || !metadata.has_audio || analysisActive} onClick={() => void act(async () => { const confirmed = metadata.audio_only || confirm('This source has no audio-only stream. Analysis may transfer the full low-resolution video. Continue?'); if (confirmed) await queue('/sessions/' + session.id + '/analysis', 'analysis', { threshold: 50, degraded_retrieval_confirmed: !metadata.audio_only }) })}>{analysisActive ? 'Analysis in progress' : analysisJob ? 'Analyze again' : 'Analyze audio'}</button><span>Audio activity measures sound changes, not clip quality.</span></div>}
          </Panel>
        </div>

        <div className="dashboard-column">
          <Panel id="recommendations" step={4} title="Recommendations" aside={<span className="heading-note"><Icon name="info" size={14} /> Audio activity is a score. Review the source.</span>}>
            {metadata && session?.candidates.length ? <div className="candidate-list">{coveredMs(session.candidates) >= metadata.duration_ms * 0.8 && <div className="soft-warning">Audio activity covers most of this recording. These ranges may not be selective.</div>}{session.candidates.map(candidate => { const added = session.sections.some(section => section.start_ms === candidate.start_ms && section.end_ms === candidate.end_ms); return <div className="candidate-row" key={candidate.id}><span className="candidate-mark"><Icon name={added ? 'check' : 'plus'} size={15} /></span><div className="candidate-main"><strong>{display(candidate.start_ms)} – {display(candidate.end_ms)}</strong><small>Duration {display(candidate.end_ms - candidate.start_ms)}</small></div><span className="activity-pill">Audio activity {candidate.activity_score}</span><button type="button" className="button button-small" disabled={busy || added || session.status === 'closing'} onClick={() => void act(() => addRange(candidate.start_ms, candidate.end_ms))}>{added ? 'Added' : 'Select'}</button></div>})}</div> : <div className="recommendation-empty"><Icon name="jobs" size={20} /><p>{!session ? 'Inspect a recording to see recommendations.' : !metadata ? 'Waiting for source inspection.' : !session.analysis_job_id ? 'Run audio analysis to discover active ranges.' : analysisActive ? 'Recommendations appear after analysis finishes.' : analysisJob?.state === 'failed' ? 'Analysis failed. You can add a range manually.' : 'No activity ranges qualified. Add a range manually.'}</p></div>}
            <div className="selected-heading"><div><Icon name="jobs" size={17} /><strong>Selected Ranges <span>({session?.sections.length || 0})</span></strong></div>{session?.sections.length ? <small>Choose one to save as an MP4</small> : null}</div>
            {session?.sections.length ? <div className="selected-list">{session.sections.map((section, index) => <div className="selected-row" key={section.id}><label className="range-choice"><input type="radio" name="export-section" checked={exportSection?.id === section.id} onChange={() => setExportSectionId(section.id)} /><span className="range-index">{index + 1}.</span><span>{display(section.start_ms)} – {display(section.end_ms)} <small>({display(section.end_ms - section.start_ms)})</small></span></label><div className="range-actions"><button type="button" className="text-button" onClick={() => beginEdit(section)}><Icon name="edit" size={14} />Edit</button><button type="button" className="text-button danger" disabled={busy} onClick={() => void act(async () => { await api('/sessions/' + session.id + '/sections/' + section.id + '?expected_revision=' + section.revision, 'DELETE', {}); setSession(await api('/sessions/' + session.id)); if (editingId === section.id) setEditingId(null) })}><Icon name="trash" size={14} />Remove</button></div>{editingId === section.id && <form className="inline-edit" onSubmit={event => { event.preventDefault(); void act(() => saveEdit(section)) }}><label>Start<input value={editStart} onChange={event => setEditStart(event.target.value)} inputMode="numeric" placeholder="HH:MM:SS" /></label><label>End<input value={editEnd} onChange={event => setEditEnd(event.target.value)} inputMode="numeric" placeholder="HH:MM:SS" /></label><button className="button button-small" disabled={busy}>Save</button><button type="button" className="button button-quiet" onClick={() => setEditingId(null)}>Cancel</button></form>}</div>)}</div> : <p className="selected-empty">No ranges selected yet. Choose a recommendation or add one below.</p>}
            {metadata && session?.status !== 'closing' && <form className="manual-range" onSubmit={event => { event.preventDefault(); void act(() => addRange(parse(start), parse(end))) }}><div className="manual-label"><Icon name="clock" size={19} /><span>Add Manual Range</span></div><label className="sr-only" htmlFor="range-start">Start time HH:MM:SS</label><input id="range-start" value={start} onChange={event => setStart(event.target.value)} inputMode="numeric" placeholder="HH:MM:SS" /><span className="range-dash">–</span><label className="sr-only" htmlFor="range-end">End time HH:MM:SS</label><input id="range-end" value={end} onChange={event => setEnd(event.target.value)} inputMode="numeric" placeholder="HH:MM:SS" /><button className="button button-small" disabled={busy}><Icon name="plus" size={14} />Add</button></form>}
          </Panel>

          <Panel id="export-settings" step={5} title="Export Settings">
            <div className="export-body"><div className="export-controls"><label>Resolution<select value={height} onChange={event => setHeight(event.target.value)} disabled={!metadata}><option value="best">Best available</option>{metadata?.heights.map(value => <option key={value} value={value}>{value}p</option>)}</select></label><label>Encoding speed<select value={encodeProfile} onChange={event => setEncodeProfile(event.target.value)} disabled={!metadata}><option value="faster">Faster CPU (larger MP4)</option><option value="standard">Smaller MP4 (slower)</option></select></label></div><div className={'capacity-box' + (exportCapacity && !exportCapacity.enough_space ? ' capacity-low' : '')}><strong><Icon name="info" size={18} /> Disk space estimate</strong>{!exportSection ? <span>Select a range to check space.</span> : !exportCapacity ? <span>Checking available space…</span> : <><span>Work: {gib(exportCapacity.work_required_bytes)} needed · {gib(exportCapacity.work_free_bytes)} free</span><span>Output: {gib(exportCapacity.output_required_bytes)} needed · {gib(exportCapacity.output_free_bytes)} free</span><small>{exportCapacity.enough_space ? 'Includes the 2 GiB reserve; actual use may vary.' : 'Insufficient space for this range.'}</small></>}</div></div>
            <div className="export-notes"><p><Icon name="info" size={15} /> Save MP4 writes the chosen range to the configured output folder.</p><p><Icon name="info" size={15} /> Download MP4 in Jobs makes an extra browser copy.</p></div>
            <button type="button" className="button button-primary export-button" disabled={busy || !metadata || !exportSection || session?.status === 'closing' || exportCapacity?.enough_space === false} onClick={() => { if (session && exportSection) void act(() => queue('/sessions/' + session.id + '/exports', 'export', { section_id: exportSection.id, height: height === 'best' ? null : Number(height), encode_profile: encodeProfile })) }}><Icon name="download" size={17} />Save selected range as MP4</button>
          </Panel>
        </div>
      </div>

      <Panel id="jobs" step={6} title="Jobs" aside={<span className="heading-note">{jobs.length} {jobs.length === 1 ? 'job' : 'jobs'} <Icon name="arrow" size={15} /></span>}>
        {jobs.length ? <div className="jobs-table" role="table" aria-label="Jobs"><div className="jobs-header" role="row"><span role="columnheader">Status</span><span role="columnheader">Task</span><span role="columnheader">Progress</span><span role="columnheader">Actions</span></div>{[...jobs].reverse().map(job => <JobRow key={job.id} job={job} title={sourceTitle} busy={busy} onCancel={() => void act(async () => { await api('/jobs/' + job.id + '/cancel', 'POST', {}) })} onDownload={() => void act(() => downloadMp4(job))} />)}</div> : <div className="jobs-empty"><Icon name="jobs" size={20} />Your inspection, analysis, and export jobs will appear here.</div>}
      </Panel>

      <section className="about-panel" id="about"><h2>About StreamScout</h2><p>StreamScout runs locally and helps you choose source footage from public recordings. Audio activity is measured sound change, not a prediction of clip quality. Saved MP4s remain on disk when you reset the session.</p></section>
    </main>
  </div>
}
