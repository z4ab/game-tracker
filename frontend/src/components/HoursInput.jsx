import { NumberInput } from '@astryxdesign/core/NumberInput'
import { useRef, useState } from 'react'

export const MAX_HOURS = 999999.9
export const toTenths = (hours) => Math.round(hours * 10) / 10

// Hours that are saved when the edit is committed (Enter or leaving the field), never on
// each keystroke or arrow-key step.
export function HoursInput({ value, onCommit, ...props }) {
  const [draft, setDraft] = useState(value)
  const [saved, setSaved] = useState(value)
  const latest = useRef(value)
  if (saved !== value) {
    setSaved(value)
    setDraft(value)
  }

  function commit() {
    const hours = toTenths(latest.current)
    if (hours !== value) onCommit(hours)
  }

  return (
    <NumberInput min={0} max={MAX_HOURS} step={0.1} isWheelEnabled={false} {...props} value={draft}
      onFocus={() => { latest.current = draft }}
      onChange={(v) => { latest.current = v; setDraft(v) }}
      onBlur={commit} onEnter={commit} />
  )
}
