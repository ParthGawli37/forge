import { useEffect, useRef, useState } from 'react'
import { useReducedMotion } from '../../components/fx/motion'
import { boxFaces, contains, project, type Camera, type Face } from './projection'
import type { ProjectStats, Status } from './stats'

const SERIES: { key: Status; label: string; color: [number, number, number] }[] = [
  { key: 'ready', label: 'Ready', color: [163, 230, 53] },
  { key: 'draft', label: 'Draft', color: [251, 191, 36] },
  { key: 'deprecated', label: 'Deprecated', color: [100, 116, 139] },
]
const MAX_PROJECTS = 8

type Hit = { face: Face; label: string }

/**
 * Rotatable 3D bar chart (projects × status) drawn on a 2D canvas with a tiny projection, so it
 * costs a few KB instead of a WebGL library. Drag or use the arrow keys to rotate; it turns slowly
 * on its own unless the user prefers reduced motion. The same numbers are in a table for screen
 * readers (rendered by the caller).
 */
export default function Bars3D({ data, describedBy }: { data: ProjectStats[]; describedBy: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const reduced = useReducedMotion()
  const view = useRef({ yaw: -0.65, pitch: 0.5, grow: reduced ? 1 : 0, drag: null as null | { x: number; y: number }, hover: null as null | { x: number; y: number } })
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  const rows = data.slice(0, MAX_PROJECTS)

  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx) return
    let frame = 0
    let last = performance.now()
    const max = Math.max(1, ...rows.flatMap((r) => SERIES.map((s) => r[s.key])))

    const draw = (now: number) => {
      const dt = Math.min(64, now - last)
      last = now
      const v = view.current
      if (!reduced && !v.drag) v.yaw += dt * 0.00012
      v.grow = Math.min(1, v.grow + dt / 900)
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      const w = canvas.clientWidth, h = canvas.clientHeight
      if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
        canvas.width = w * dpr
        canvas.height = h * dpr
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)
      const nx = Math.max(rows.length, 1), nz = SERIES.length
      const span = Math.max(nx, nz)
      const cam: Camera = { yaw: v.yaw, pitch: v.pitch, distance: span * 3, scale: Math.min(w / (span * 1.5), h / 4.4), cx: w / 2, cy: h * 0.7 }
      const ox = -nx / 2, oz = -nz / 2

      // floor grid
      ctx.lineWidth = 1
      ctx.strokeStyle = 'rgba(148,163,184,0.18)'
      for (const f of boxFaces([ox - 0.2, -0.02, oz - 0.2], [ox + nx + 0.2, 0, oz + nz + 0.2], cam).slice(0, 1)) {
        ctx.beginPath()
        f.points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)))
        ctx.closePath()
        ctx.fillStyle = 'rgba(34,211,238,0.05)'
        ctx.fill()
        ctx.stroke()
      }

      const faces: (Face & { rgb: [number, number, number]; label: string })[] = []
      const ease = 1 - Math.pow(1 - v.grow, 3)
      rows.forEach((r, i) => {
        SERIES.forEach((s, j) => {
          const value = r[s.key]
          const height = Math.max(0.04, (value / max) * 2.6 * ease)
          const x = ox + i + 0.18, z = oz + j + 0.18
          for (const f of boxFaces([x, 0, z], [x + 0.64, height, z + 0.64], cam)) {
            faces.push({ ...f, rgb: s.color, label: `${r.name}: ${value} ${s.label.toLowerCase()}` })
          }
        })
      })
      faces.sort((a, b) => b.depth - a.depth)
      let hit: Hit | null = null
      for (const f of faces) {
        ctx.beginPath()
        f.points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)))
        ctx.closePath()
        const [r, g, b] = f.rgb.map((c) => Math.round(c * f.shade))
        ctx.fillStyle = `rgba(${r},${g},${b},0.92)`
        ctx.fill()
        ctx.strokeStyle = `rgba(${f.rgb.join(',')},0.9)`
        ctx.stroke()
        if (v.hover && contains(f.points, v.hover.x, v.hover.y)) hit = { face: f, label: f.label }
      }
      if (hit) {
        ctx.beginPath()
        hit.face.points.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)))
        ctx.closePath()
        ctx.lineWidth = 2
        ctx.strokeStyle = '#ffffff'
        ctx.stroke()
      }
      const found = hit as Hit | null
      setTip((prev) => {
        if (!found || !v.hover) return prev ? null : prev
        if (prev?.text === found.label && prev.x === v.hover.x && prev.y === v.hover.y) return prev
        return { x: v.hover.x, y: v.hover.y, text: found.label }
      })

      // project labels along the front edge
      ctx.fillStyle = 'rgba(226,232,240,0.85)'
      ctx.font = '600 11px system-ui, sans-serif'
      ctx.textAlign = 'center'
      rows.forEach((r, i) => {
        const a = project([ox + i + 0.5, 0, oz - 0.45], cam)
        const b = project([ox + i + 0.5, 0, oz + nz + 0.45], cam)
        const pt = a.depth < b.depth ? a : b // the edge nearest the viewer
        ctx.fillText(r.name.length > 12 ? `${r.name.slice(0, 11)}…` : r.name, pt.x, pt.y + 14)
      })

      const animating = !reduced || v.grow < 1 || v.drag
      if (animating) frame = requestAnimationFrame(draw)
    }
    frame = requestAnimationFrame(draw)
    const redraw = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(draw)
    }
    canvas.addEventListener('forge:redraw', redraw)
    return () => {
      cancelAnimationFrame(frame)
      canvas.removeEventListener('forge:redraw', redraw)
    }
  }, [rows, reduced])

  const redraw = () => canvasRef.current?.dispatchEvent(new Event('forge:redraw'))
  const point = (e: React.PointerEvent) => {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  return (
    <div className="chart-wrap">
      <canvas
        ref={canvasRef}
        tabIndex={0}
        role="img"
        aria-label="3D bar chart of test cases by project and status. Use the arrow keys to rotate."
        aria-describedby={describedBy}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture?.(e.pointerId)
          view.current.drag = point(e)
          redraw()
        }}
        onPointerMove={(e) => {
          const p = point(e)
          const v = view.current
          if (v.drag) {
            v.yaw += (p.x - v.drag.x) * 0.01
            v.pitch = Math.max(0.12, Math.min(1.25, v.pitch + (p.y - v.drag.y) * 0.006))
            v.drag = p
          }
          v.hover = e.pointerType === 'mouse' || v.drag ? p : null
          if (reduced) redraw()
        }}
        onPointerUp={() => {
          view.current.drag = null
        }}
        onPointerLeave={() => {
          view.current.hover = null
          setTip(null)
          if (reduced) redraw()
        }}
        onKeyDown={(e) => {
          const v = view.current
          const step = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, -0.08], ArrowDown: [0, 0.08] }[e.key]
          if (!step) return
          e.preventDefault()
          v.yaw += step[0]
          v.pitch = Math.max(0.12, Math.min(1.25, v.pitch + step[1]))
          redraw()
        }}
      />
      {tip && (
        <span className="chart-tip" style={{ left: tip.x, top: tip.y }}>
          {tip.text}
        </span>
      )}
    </div>
  )
}
