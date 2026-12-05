const COLORS = ['#22d3ee', '#a78bfa', '#a3e635', '#fbbf24', '#fb7185']

/** A short confetti burst on a full-screen canvas. ~1.6 s, then the canvas is cleared. */
export function burst(canvas: HTMLCanvasElement, count = 140) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const w = (canvas.width = window.innerWidth * dpr)
  const h = (canvas.height = window.innerHeight * dpr)
  const parts = Array.from({ length: count }, () => ({
    x: w / 2 + (Math.random() - 0.5) * w * 0.2,
    y: h * 0.75,
    vx: (Math.random() - 0.5) * 22 * dpr,
    vy: -(12 + Math.random() * 16) * dpr,
    r: (3 + Math.random() * 4) * dpr,
    a: Math.random() * Math.PI,
    va: (Math.random() - 0.5) * 0.4,
    c: COLORS[Math.floor(Math.random() * COLORS.length)],
  }))
  const start = performance.now()
  const frame = (now: number) => {
    const t = now - start
    ctx.clearRect(0, 0, w, h)
    for (const p of parts) {
      p.vy += 0.55 * dpr
      p.vx *= 0.985
      p.x += p.vx
      p.y += p.vy
      p.a += p.va
      ctx.save()
      ctx.globalAlpha = Math.max(0, 1 - t / 1600)
      ctx.translate(p.x, p.y)
      ctx.rotate(p.a)
      ctx.fillStyle = p.c
      ctx.fillRect(-p.r, -p.r / 2, p.r * 2, p.r)
      ctx.restore()
    }
    if (t < 1600) requestAnimationFrame(frame)
    else ctx.clearRect(0, 0, w, h)
  }
  requestAnimationFrame(frame)
}
