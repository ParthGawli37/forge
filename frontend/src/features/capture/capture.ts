/**
 * Quick screenshot capture for bug reports. Everything stays in the browser: the image is never
 * uploaded, and it is only copied or downloaded when the user asks (ADR 0013).
 */

export const canCaptureScreen = () =>
  typeof navigator !== 'undefined' && typeof navigator.mediaDevices?.getDisplayMedia === 'function'

/**
 * Asks the browser to share this tab (Chrome offers it first), grabs one frame as a PNG data URL
 * and stops sharing at once. Must be called from a user gesture. Throws if the user cancels.
 */
export async function grabScreen(): Promise<string> {
  const stream = await navigator.mediaDevices.getDisplayMedia({
    video: { displaySurface: 'browser' },
    audio: false,
    preferCurrentTab: true,
  } as DisplayMediaStreamOptions)
  try {
    const video = document.createElement('video')
    video.muted = true
    video.srcObject = stream
    await video.play()
    // Let the browser's share prompt disappear before taking the frame.
    await new Promise((r) => setTimeout(r, 350))
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    canvas.getContext('2d')?.drawImage(video, 0, 0)
    return canvas.toDataURL('image/png')
  } finally {
    stream.getTracks().forEach((t) => t.stop())
  }
}

/** Reads an image file (picked or pasted) as a data URL; data: is the only image source the CSP allows besides self. */
export function readImageFile(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    if (!file.type.startsWith('image/')) return reject(new Error('Not an image'))
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error ?? new Error('Could not read the file'))
    reader.readAsDataURL(file)
  })
}

export type BugContext = { notes: string; path: string; when: Date; userAgent: string; width: number; height: number; dpr: number; fileName: string }

/** A Markdown bug report skeleton with the environment filled in, ready to paste into any tracker. */
export function buildBugReport(c: BugContext): string {
  const lines = c.notes.trim().split('\n')
  const title = lines[0]?.trim() || 'Describe the bug in one line'
  const body = lines.slice(1).join('\n').trim()
  return [
    `## Bug: ${title}`,
    '',
    `**Where:** ${c.path}`,
    `**When:** ${c.when.toISOString()}`,
    `**Browser:** ${c.userAgent}`,
    `**Screen:** ${c.width}×${c.height} @${c.dpr}x`,
    '',
    '### Steps to reproduce',
    '1. ',
    '',
    '### Expected',
    '',
    '### Actual',
    body || '(what happened instead)',
    '',
    `### Screenshot`,
    `Attached: ${c.fileName}`,
  ].join('\n')
}

export const captureFileName = (when: Date) =>
  `forge-capture-${when.toISOString().slice(0, 19).replace(/[:T]/g, '-')}.png`

export type Shape = { kind: 'box' | 'pen'; points: { x: number; y: number }[] }

/** Paints the screenshot and the annotations onto `canvas` at the image's full resolution. */
export function paint(canvas: HTMLCanvasElement, image: HTMLImageElement, shapes: Shape[]) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  canvas.width = image.naturalWidth
  canvas.height = image.naturalHeight
  ctx.drawImage(image, 0, 0)
  const lw = Math.max(3, Math.round(image.naturalWidth / 400))
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  for (const s of shapes) {
    if (s.points.length < 2) continue
    ctx.lineWidth = lw
    ctx.strokeStyle = '#fb7185'
    ctx.shadowColor = 'rgba(0,0,0,0.6)'
    ctx.shadowBlur = lw * 2
    if (s.kind === 'box') {
      const [a, b] = [s.points[0], s.points[s.points.length - 1]]
      ctx.fillStyle = 'rgba(251,113,133,0.12)'
      ctx.fillRect(a.x, a.y, b.x - a.x, b.y - a.y)
      ctx.strokeRect(a.x, a.y, b.x - a.x, b.y - a.y)
    } else {
      ctx.beginPath()
      s.points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)))
      ctx.stroke()
    }
    ctx.shadowBlur = 0
  }
}
