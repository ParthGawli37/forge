const R = 52
const C = 2 * Math.PI * R

/** Ring gauge for the share of runnable cases that are ready. */
export function ReadinessRing({ value }: { value: number }) {
  const pct = Math.round(value * 100)
  return (
    <svg className="ring" viewBox="0 0 120 120" role="img" aria-label={`${pct}% of active test cases are ready`}>
      <defs>
        <linearGradient id="ring-grad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#a3e635" />
          <stop offset="100%" stopColor="#22d3ee" />
        </linearGradient>
      </defs>
      <circle className="track" cx="60" cy="60" r={R} />
      <circle
        className="value"
        cx="60"
        cy="60"
        r={R}
        strokeDasharray={C}
        strokeDashoffset={C * (1 - value)}
        transform="rotate(-90 60 60)"
      />
      <text x="60" y="68" textAnchor="middle">
        {pct}%
      </text>
    </svg>
  )
}
