import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { useLocation } from 'react-router'
import { useFx } from '../../components/fx/fxContext'
import { Icon } from '../../components/Icon'
import { buildBugReport, captureFileName, paint, readImageFile, type Shape } from './capture'

/**
 * Annotate a screenshot (box or pen), write what went wrong, then copy the image, download it,
 * or copy a ready-made Markdown bug report. Works without screen capture too: pick or paste an
 * image, which is how phones (no getDisplayMedia) use it.
 */
export function CaptureStudio({ image, open, onClose, onImage }: { image: string | null; open: boolean; onClose: () => void; onImage: (url: string) => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const img = useRef<HTMLImageElement | null>(null)
  const drawing = useRef<Shape | null>(null)
  const [tool, setTool] = useState<Shape['kind']>('box')
  const [shapes, setShapes] = useState<Shape[]>([])
  const [notes, setNotes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [when] = useState(() => new Date())
  const location = useLocation()
  const fx = useFx()

  useEffect(() => {
    const d = dialog.current
    if (!d) return
    if (open && !d.open) {
      if (typeof d.showModal === 'function') d.showModal()
      else d.setAttribute('open', '')
    } else if (!open && d.open) {
      if (typeof d.close === 'function') d.close()
      else d.removeAttribute('open')
    }
  }, [open])

  // Load the image whenever it changes; annotations belong to one image.
  useEffect(() => {
    if (!image) return
    const el = new Image()
    el.onload = () => {
      img.current = el
      if (canvas.current) paint(canvas.current, el, [])
    }
    el.src = image
  }, [image])

  useEffect(() => {
    if (canvas.current && img.current) paint(canvas.current, img.current, shapes)
  }, [shapes])

  const toImage = (e: PointerEvent<HTMLCanvasElement>) => {
    const c = e.currentTarget
    const r = c.getBoundingClientRect()
    return { x: ((e.clientX - r.left) / r.width) * c.width, y: ((e.clientY - r.top) / r.height) * c.height }
  }
  const redrawLive = () => {
    if (canvas.current && img.current) paint(canvas.current, img.current, drawing.current ? [...shapes, drawing.current] : shapes)
  }

  const fromFile = async (file: Blob | null | undefined) => {
    if (!file) return
    try {
      setError(null)
      const url = await readImageFile(file)
      setShapes([])
      onImage(url)
    } catch {
      setError('That file is not an image.')
    }
  }

  const blob = () =>
    new Promise<Blob>((resolve, reject) =>
      canvas.current?.toBlob((b) => (b ? resolve(b) : reject(new Error('empty'))), 'image/png') ?? reject(new Error('no canvas')),
    )
  const fileName = captureFileName(when)

  const copyImage = async () => {
    try {
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob() })])
      fx.toast('Screenshot copied. Paste it into your bug tracker.')
    } catch {
      setError('This browser blocked copying images. Use Download instead.')
    }
  }
  const download = () => {
    const a = document.createElement('a')
    a.href = canvas.current?.toDataURL('image/png') ?? ''
    a.download = fileName
    a.click()
    fx.toast(`Saved ${fileName}`)
  }
  const copyReport = async () => {
    const md = buildBugReport({
      notes,
      path: location.pathname,
      when,
      userAgent: navigator.userAgent,
      width: window.innerWidth,
      height: window.innerHeight,
      dpr: window.devicePixelRatio || 1,
      fileName,
    })
    try {
      await navigator.clipboard.writeText(md)
      fx.celebrate('+15 XP · Bug report copied. Nice catch!')
    } catch {
      setError('Could not reach the clipboard.')
    }
  }

  return (
    <dialog
      ref={dialog}
      className="studio"
      aria-labelledby="studio-title"
      onClose={onClose}
      onCancel={onClose}
      onPaste={(e) => void fromFile(Array.from(e.clipboardData.files).find((f) => f.type.startsWith('image/')))}
    >
      <div className="studio-head">
        <h2 id="studio-title">
          <Icon name="camera" /> Bug capture
        </h2>
        <button type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
      <div className="studio-body">
        <div className="studio-canvas">
          {image ? (
            <canvas
              ref={canvas}
              aria-label="Screenshot. Drag to draw a highlight."
              onPointerDown={(e) => {
                e.currentTarget.setPointerCapture?.(e.pointerId)
                drawing.current = { kind: tool, points: [toImage(e)] }
              }}
              onPointerMove={(e) => {
                if (!drawing.current) return
                const p = toImage(e)
                if (tool === 'box') drawing.current.points = [drawing.current.points[0], p]
                else drawing.current.points.push(p)
                redrawLive()
              }}
              onPointerUp={() => {
                const s = drawing.current
                drawing.current = null
                if (s && s.points.length > 1) setShapes((list) => [...list, s])
              }}
            />
          ) : (
            <div className="studio-empty">
              <p>Paste a screenshot (Ctrl+V), or pick an image.</p>
              <label className="button">
                Choose image
                <input type="file" accept="image/*" className="visually-hidden" onChange={(e) => void fromFile(e.target.files?.[0])} />
              </label>
            </div>
          )}
        </div>
        <div className="studio-side">
          <div className="toolbar" role="toolbar" aria-label="Annotation tools">
            <button type="button" className="secondary" aria-pressed={tool === 'box'} onClick={() => setTool('box')}>
              <Icon name="box" /> Box
            </button>
            <button type="button" className="secondary" aria-pressed={tool === 'pen'} onClick={() => setTool('pen')}>
              <Icon name="pen" /> Pen
            </button>
            <button type="button" className="secondary" disabled={!shapes.length} onClick={() => setShapes((s) => s.slice(0, -1))}>
              <Icon name="undo" /> Undo
            </button>
          </div>
          <label>
            What went wrong?
            <textarea
              value={notes}
              placeholder={'First line becomes the title\nThen describe what happened'}
              onChange={(e) => setNotes(e.target.value)}
            />
          </label>
          {error && <p role="alert">{error}</p>}
          <button type="button" disabled={!image} onClick={() => void copyReport()}>
            Copy bug report
          </button>
          <button type="button" className="secondary" disabled={!image} onClick={() => void copyImage()}>
            Copy image
          </button>
          <button type="button" className="secondary" disabled={!image} onClick={download}>
            Download PNG
          </button>
          <p className="hint">The screenshot stays on this device. Nothing is uploaded.</p>
        </div>
      </div>
    </dialog>
  )
}
