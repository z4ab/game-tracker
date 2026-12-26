import { Badge } from '@astryxdesign/core/Badge'
import { Button } from '@astryxdesign/core/Button'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { NumberInput } from '@astryxdesign/core/NumberInput'
import { Selector } from '@astryxdesign/core/Selector'
import { VStack } from '@astryxdesign/core/VStack'
import { useState } from 'react'
import { api } from '../api.js'
import { capitalize, STATUS_OPTIONS } from '../format.js'
import { useAction } from '../hooks.js'
import { ConfirmButton } from './ConfirmButton.jsx'
import { MAX_HOURS, toTenths } from './HoursInput.jsx'
import { Announce, ErrorBanner } from './status.jsx'

const STATUS_BADGE = { backlog: 'neutral', playing: 'blue', completed: 'green' }

function EntryFields({ entry, pending, onSave }) {
  const [status, setStatus] = useState(entry?.status ?? 'backlog')
  const [hours, setHours] = useState(entry?.hours_played ?? 0)
  return (
    <HStack gap={3} align="end" wrap="wrap">
      <Selector label="Status" options={STATUS_OPTIONS} value={status} onChange={setStatus} width={160} />
      <NumberInput label="Hours played" min={0} max={MAX_HOURS} step={0.1} isWheelEnabled={false}
        value={hours} onChange={setHours} width={130} />
      <Button label={entry ? 'Save changes' : 'Add to library'} variant="primary" isLoading={pending}
        onClick={() => onSave(status, toTenths(hours))} />
    </HStack>
  )
}

// The signed-in user's library entry for one game: add it, change it or remove it.
export function LibrarySection({ gameId, title, entry, onChanged }) {
  const { run, pending, error } = useAction()
  const [done, setDone] = useState('')

  // Reload after a failure too: after a 409 the form must show what is really stored.
  const write = (message, path, options) => run(async () => {
    setDone('')
    try {
      await api(path, options)
      setDone(message)
    } finally {
      onChanged()
    }
  })

  function save(status, hours) {
    if (!entry) {
      write('Added to your library.', '/me/library', { method: 'POST', body: { game_id: gameId, status, hours_played: hours } })
      return
    }
    write('Saved.', `/me/library/${gameId}`, {
      method: 'PUT',
      body: { status, hours_played: hours, expected_status: entry.status, expected_hours_played: entry.hours_played },
    })
  }

  return (
    <VStack gap={3}>
      <HStack justify="between" align="center" gap={2}>
        <Heading level={2}>{entry ? 'In your library' : 'Add to your library'}</Heading>
        {entry && <Badge label={capitalize(entry.status)} variant={STATUS_BADGE[entry.status]} />}
      </HStack>
      {/* The key resets the fields to the stored entry after each reload. */}
      <EntryFields key={`${entry?.status}|${entry?.hours_played}`} entry={entry} pending={pending} onSave={save} />
      {entry && (
        <HStack>
          <ConfirmButton label="Remove from library" variant="ghost" size="sm" isLoading={pending}
            title="Remove from your library?" description={`${title} and the hours recorded for it will be removed.`} actionLabel="Remove"
            onConfirm={() => write('Removed from your library.', `/me/library/${gameId}`, { method: 'DELETE' })} />
        </HStack>
      )}
      <ErrorBanner error={error} />
      <Announce>{done}</Announce>
    </VStack>
  )
}
