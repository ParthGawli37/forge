import { useCountUp } from '../../components/fx/motion'

/** A stat tile whose number counts up. The final value is what assistive tech reads. */
export function Kpi({ label, value, note, tone }: { label: string; value: number; note?: string; tone?: string }) {
  const shown = useCountUp(value)
  return (
    <div className={`panel kpi${tone ? ` tone-${tone}` : ''}`}>
      <p className="kpi-label">{label}</p>
      <p className="kpi-value">
        <span aria-hidden="true">{shown}</span>
        <span className="visually-hidden">{value}</span>
      </p>
      {note && <p className="kpi-note">{note}</p>}
    </div>
  )
}
