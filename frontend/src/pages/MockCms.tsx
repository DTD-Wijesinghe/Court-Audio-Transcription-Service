import { useEffect, useState } from 'react'
import {
  downloadTranscript,
  finalizeTranscript,
  generateVerifiedOutputs,
  getTranscript,
  getUploadJob,
  uploadAudio,
} from '../api/transcriptionApi'
import type { TranscriptItem, UploadJob } from '../api/transcriptionApi'
import { displayError } from '../api/systemErrors'
import Header from '../components/shared/Header'
import Footer from '../components/shared/Footer'
import './MockCms.css'

const TERMINAL = new Set<UploadJob['status']>(['completed', 'failed'])

function jobMessage(job: UploadJob | null) {
  if (!job) return 'Waiting for an audio file.'
  if (job.status === 'failed') return `${job.error?.message || job.message || 'Processing failed'}${job.errorCode ? ` (${job.errorCode})` : ''}`
  return job.message || job.status.replaceAll('_', ' ')
}

export default function MockCms() {
  const [caseNumber, setCaseNumber] = useState('')
  const [hearingDate, setHearingDate] = useState(new Date().toISOString().slice(0, 10))
  const [file, setFile] = useState<File | null>(null)
  const [job, setJob] = useState<UploadJob | null>(null)
  const [transcript, setTranscript] = useState<TranscriptItem | null>(null)
  const [languages, setLanguages] = useState<string[]>([])
  const [includeProceeding, setIncludeProceeding] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    if (!job || TERMINAL.has(job.status)) return
    const activeJob = job
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined

    async function poll() {
      try {
        const next = await getUploadJob(activeJob.id)
        if (cancelled) return
        setJob(next)
        if (next.status === 'completed' && next.transcript?.id) {
          const detail = await getTranscript(next.transcript.id)
          if (!cancelled) setTranscript(detail)
        }
        if (!cancelled && !TERMINAL.has(next.status)) timer = setTimeout(poll, 1500)
      } catch (err) {
        if (!cancelled) setError(displayError(err, 'Could not read job status'))
        if (!cancelled) timer = setTimeout(poll, 2500)
      }
    }

    timer = setTimeout(poll, 500)
    return () => { cancelled = true; if (timer) clearTimeout(timer) }
  }, [job?.id, job?.status])

  async function handleUpload() {
    if (!file || !caseNumber.trim()) {
      setError('Enter a case number and select an audio file. (Error code: REQ-0001)')
      return
    }
    setBusy(true); setError(''); setNotice(''); setTranscript(null)
    try {
      const created = await uploadAudio({ files: [file], caseNumber: caseNumber.trim(), hearingDate })
      setJob(created)
      setNotice('CMS request accepted. Processing has started.')
    } catch (err) {
      setError(displayError(err, 'Could not submit the CMS request'))
    } finally { setBusy(false) }
  }

  async function handleApprove() {
    if (!transcript?.id || !transcript.transcriptText.trim()) return
    setBusy(true); setError('')
    try {
      const updated = await finalizeTranscript(transcript.id, transcript.transcriptText)
      setTranscript(updated)
      setNotice('Transcript approved. You can now generate proceeding and translations.')
    } catch (err) { setError(displayError(err, 'Could not approve transcript')) }
    finally { setBusy(false) }
  }

  async function handleGenerate() {
    if (!transcript?.id || !transcript.finalized) return
    if (!includeProceeding && languages.length === 0) {
      setError('Select Proceeding or at least one language. (Error code: REQ-0001)')
      return
    }
    setBusy(true); setError('')
    try {
      const created = await generateVerifiedOutputs(transcript.id, languages, includeProceeding)
      setJob(created)
      setNotice('Proceeding and translations are generating in the background.')
    } catch (err) { setError(displayError(err, 'Could not start output generation')) }
    finally { setBusy(false) }
  }

  const outputReady = Boolean(transcript?.hasSummary || transcript?.translations?.length)

  return (
    <div className="mock-cms-page">
      <Header />
      <main className="mock-cms-main">
        <div className="mock-cms-kicker">TEST CLIENT</div>
        <h1>Mock Court Management System</h1>
        <p className="mock-cms-intro">A small CMS simulator for testing the Court Audio API without the real CMS.</p>

        <section className="mock-cms-card">
          <h2>1. Submit court audio</h2>
          <div className="mock-cms-grid">
            <label>Case number<input value={caseNumber} onChange={e => setCaseNumber(e.target.value)} placeholder="HC/2027/001" /></label>
            <label>Hearing date<input type="date" value={hearingDate} onChange={e => setHearingDate(e.target.value)} /></label>
          </div>
          <label>Audio file<input type="file" accept=".mp3,.wav,.flac" onChange={e => setFile(e.target.files?.[0] || null)} /></label>
          <button className="mock-cms-primary" onClick={() => void handleUpload()} disabled={busy || Boolean(job && !TERMINAL.has(job.status))}>{busy ? 'Sending...' : 'Send CMS API Request'}</button>
        </section>

        <section className="mock-cms-card">
          <h2>2. Job status</h2>
          <div className={`mock-cms-status ${job?.status === 'failed' ? 'failed' : job?.status === 'completed' ? 'done' : ''}`}>
            <strong>{job ? job.status.replaceAll('_', ' ').toUpperCase() : 'NOT STARTED'}</strong>
            <span>{jobMessage(job)}</span>
          </div>
          {job?.id && <div className="mock-cms-job-id">Job ID: {job.id}</div>}
        </section>

        {transcript && (
          <>
            <section className="mock-cms-card">
              <h2>3. Review and approve transcript</h2>
              <textarea className="mock-cms-transcript" value={transcript.transcriptText} readOnly />
              <button className="mock-cms-primary" onClick={() => void handleApprove()} disabled={busy || transcript.finalized}>{transcript.finalized ? 'Transcript Approved' : 'Approve Transcript'}</button>
            </section>

            {transcript.finalized && (
              <section className="mock-cms-card">
                <h2>4. Generate outputs</h2>
                <div className="mock-cms-options">
                  {['si', 'ta', 'en'].map(code => <label key={code}><input type="checkbox" checked={languages.includes(code)} onChange={e => setLanguages(current => e.target.checked ? [...current, code] : current.filter(item => item !== code))} disabled={busy} /> {code === 'si' ? 'Sinhala' : code === 'ta' ? 'Tamil' : 'English'}</label>)}
                  <label><input type="checkbox" checked={includeProceeding} onChange={e => setIncludeProceeding(e.target.checked)} disabled={busy} /> Proceeding</label>
                </div>
                <button className="mock-cms-primary" onClick={() => void handleGenerate()} disabled={busy || Boolean(job && !TERMINAL.has(job.status))}>{busy ? 'Starting...' : 'Generate Proceeding and Translations'}</button>
              </section>
            )}
          </>
        )}

        {outputReady && transcript && (
          <section className="mock-cms-card">
            <h2>5. Results returned to CMS</h2>
            <div className="mock-cms-downloads">
              {transcript.hasSummary && <button onClick={() => void downloadTranscript(transcript.id, 'summary')}>Download Proceeding</button>}
              {transcript.translations?.map(item => <button key={item.filename} onClick={() => void downloadTranscript(transcript.id, 'translation_combined')}>Download {item.language}</button>)}
            </div>
          </section>
        )}

        {notice && <div className="mock-cms-notice">{notice}</div>}
        {error && <div className="mock-cms-error">{error}</div>}
      </main>
      <Footer />
    </div>
  )
}
