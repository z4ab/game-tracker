import { NumberInput } from '@astryxdesign/core/NumberInput'
import { useLayoutEffect, useRef, useState } from 'react'

export const MAX_HOURS = 999999.9
export const toTenths = (hours) => Math.round(hours * 10) / 10

// Hours that are saved when the edit is committed (Enter or leaving the field), never on
// each keystroke or arrow-key step.
export function HoursInput({ value, onCommit, ...props }) {
  // The text being edited, and the number this field last committed or was given.
  const [field, setField] = useState({ value, draft: value, committed: value, revision: 0 })
  const latest = useRef(value)
  const focused = useRef(false)
  const [refocus, setRefocus] = useState(false)

  // A value this field did not commit (another device, or a refused save) replaces the text.
  // NumberInput keeps typed text after Enter and would commit it again on blur, over the
  // newer value, so it has to be remounted.
  if (field.value !== value) {
    const replaced = value !== field.committed
    setField({ value, draft: value, committed: value, revision: field.revision + (replaced ? 1 : 0) })
  }

  useLayoutEffect(() => { latest.current = field.draft }, [field.draft])
  useLayoutEffect(() => { setRefocus(focused.current) }, [field.revision])

  function commit() {
    const hours = toTenths(latest.current)
    if (hours === value) return
    setField((f) => ({ ...f, committed: hours }))
    onCommit(hours)
  }

  return (
    <NumberInput key={field.revision} min={0} max={MAX_HOURS} step={0.1} isWheelEnabled={false} {...props}
      value={field.draft} hasAutoFocus={refocus}
      onFocus={() => { focused.current = true }}
      onChange={(draft) => { latest.current = draft; setField((f) => ({ ...f, draft })) }}
      onBlur={() => { focused.current = false; commit() }} onEnter={commit} />
  )
}
