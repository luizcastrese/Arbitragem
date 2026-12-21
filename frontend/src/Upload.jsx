import { useRef, useState } from 'react'
import { AlertTriangle, Upload } from 'lucide-react'

// Envio direto no item do checklist: PDF, foto (JPG ou PNG) ou PDF
// escaneado. O arquivo entra no caso já vinculado ao item. A legenda é o que
// a Valinor lê de uma foto: ela não interpreta imagens.
export const UPLOAD_ACCEPT = 'application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png'
const CAPTION_MAX = 280

export function ChecklistUpload({ item, onUpload, busy, prominent = false }) {
  const input = useRef(null)
  const [file, setFile] = useState(null)
  const [caption, setCaption] = useState('')
  const [notice, setNotice] = useState(null)
  const image = file && /^image\//.test(file.type || '') || /\.(jpe?g|png)$/i.test(file?.name || '')

  function reset() {
    setFile(null)
    setCaption('')
    if (input.current) input.current.value = ''
  }

  async function send(event) {
    event.preventDefault()
    if (!file) return
    const result = await onUpload(item, file, caption.trim())
    if (result?.ok || result?.uploaded) {
      const text = [result.ok ? '' : result.message, result.warning || (result.ok ? result.message : '')].filter(Boolean).join(' ')
      setNotice({ tone: result.warning || !result.ok ? 'warning' : 'ok', text })
      reset()
    }
  }

  return <form className="checklist-upload-form" onSubmit={send}>
    <label className={`checklist-upload ${prominent ? 'prominent' : ''} ${busy ? 'disabled' : ''}`}>
      <Upload size={prominent ? 18 : 15} aria-hidden="true" />
      <span>{file ? file.name : prominent ? 'Escolher arquivo ou tirar foto' : 'Enviar PDF ou foto'}</span>
      <input ref={input} type="file" accept={UPLOAD_ACCEPT} disabled={busy}
        aria-label={`Enviar PDF ou foto e vincular a ${item.label}`}
        onChange={event => { setNotice(null); setFile(event.target.files?.[0] || null) }} />
    </label>
    {file && <>
      <input className="checklist-caption" value={caption} maxLength={CAPTION_MAX}
        aria-label="Legenda curta (opcional)"
        placeholder={image ? 'Legenda: o que a foto mostra (ex.: box do banheiro trincado)' : 'Legenda curta (opcional)'}
        onChange={event => setCaption(event.target.value)} />
      {image && !caption.trim() && <small className="checklist-caption-hint">Sem legenda, a Valinor só lê o texto que aparecer na foto.</small>}
      <div className="checklist-upload-actions">
        <button className={prominent ? 'button primary' : 'button secondary compact'} disabled={busy}>Enviar</button>
        <button type="button" className="button ghost compact" onClick={reset} disabled={busy}>Cancelar</button>
      </div>
    </>}
    {notice && <small className={`checklist-upload-notice ${notice.tone}`} role="status">
      {notice.tone === 'warning' && <AlertTriangle size={14} aria-hidden="true" />} {notice.text}
    </small>}
  </form>
}
