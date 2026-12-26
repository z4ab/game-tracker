import { AlertDialog } from '@astryxdesign/core/AlertDialog'
import { Button } from '@astryxdesign/core/Button'
import { useState } from 'react'

// A destructive button that asks first.
export function ConfirmButton({ label, title, description, actionLabel, onConfirm, ...button }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button label={label} {...button} onClick={() => setOpen(true)} />
      {open && (
        <AlertDialog isOpen onOpenChange={setOpen} title={title} description={description} actionLabel={actionLabel}
          onAction={() => { setOpen(false); onConfirm() }} />
      )}
    </>
  )
}
