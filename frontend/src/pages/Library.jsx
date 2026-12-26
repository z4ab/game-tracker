import { Badge } from '@astryxdesign/core/Badge'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { Selector } from '@astryxdesign/core/Selector'
import { Tab, TabList } from '@astryxdesign/core/TabList'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { useRef, useState } from 'react'
import { api } from '../api.js'
import { ConfirmButton } from '../components/ConfirmButton.jsx'
import { GamePicker } from '../components/GamePicker.jsx'
import { HoursInput } from '../components/HoursInput.jsx'
import { Page } from '../components/Page.jsx'
import { gameColumn, useNarrow } from '../components/ReleaseTable.jsx'
import { Announce, ErrorBanner, Loaded } from '../components/status.jsx'
import { capitalize, formatDate, STATUS_OPTIONS, STATUSES } from '../format.js'
import { useLoad, useQuery } from '../hooks.js'

export function Library({ user }) {
  const { params, update } = useQuery()
  const tab = STATUSES.includes(params.get('tab')) ? params.get('tab') : 'all'
  const library = useLoad('library', (signal) => api('/me/library', { signal }))
  const [error, setError] = useState(null)
  const [done, setDone] = useState('')
  const narrow = useNarrow()
  const [busy, setBusy] = useState([]) // game ids with a write in flight
  const inFlight = useRef(new Set())

  // One write per row at a time, since the next one must expect what this one stored.
  async function write(id, send, message) {
    if (inFlight.current.has(id)) return
    inFlight.current.add(id)
    setBusy([...inFlight.current])
    setError(null)
    setDone('')
    try {
      await send()
      setDone(message)
    } catch (e) {
      setError(e)
      library.reload()
    } finally {
      inFlight.current.delete(id)
      setBusy([...inFlight.current])
    }
  }

  // The server only saves if the row still holds what this page showed, else it answers 409.
  const save = (entry, change) => write(entry.game_id, () => {
    library.setData((rows) => rows.map((r) => (r.game_id === entry.game_id ? { ...r, ...change } : r)))
    return api(`/me/library/${entry.game_id}`, {
      method: 'PUT',
      body: {
        status: entry.status,
        hours_played: entry.hours_played,
        ...change,
        expected_status: entry.status,
        expected_hours_played: entry.hours_played,
      },
    })
  }, `${entry.title} saved.`)

  const remove = (entry) => write(entry.game_id, async () => {
    await api(`/me/library/${entry.game_id}`, { method: 'DELETE' })
    library.setData((rows) => rows.filter((r) => r.game_id !== entry.game_id))
  }, `${entry.title} removed.`)

  const entries = library.data ?? []
  const count = (s) => entries.filter((e) => e.status === s).length
  const shown = tab === 'all' ? entries : entries.filter((e) => e.status === tab)

  const wide = [
    gameColumn,
    {
      key: 'status', header: 'Status', width: 190,
      renderCell: (e) => (
        <Selector label={`Status of ${e.title}`} isLabelHidden size="sm" variant="ghost" options={STATUS_OPTIONS}
          value={e.status} isReadOnly={busy.includes(e.game_id)} width={150}
          onChange={(status) => { if (status !== e.status) save(e, { status }) }} />
      ),
    },
    {
      key: 'hours_played', header: 'Hours', width: 130,
      renderCell: (e) => (
        <HoursInput label={`Hours played in ${e.title}`} isLabelHidden size="sm" value={e.hours_played}
          isReadOnly={busy.includes(e.game_id)} onCommit={(hours_played) => save(e, { hours_played })} />
      ),
    },
    { key: 'added_at', header: 'Added', width: 130, renderCell: (e) => <Text color="secondary" hasTabularNumbers>{formatDate(e.added_at)}</Text> },
    {
      key: 'remove', header: 'Actions', width: 110, align: 'end',
      renderCell: (e) => (
        <ConfirmButton label={`Remove ${e.title}`} size="sm" variant="ghost" isLoading={busy.includes(e.game_id)}
          title="Remove from your library?" description={`${e.title} and the hours recorded for it will be removed.`}
          actionLabel="Remove" onConfirm={() => remove(e)}>
          Remove
        </ConfirmButton>
      ),
    },
  ]

  // On a phone, one cell holds the title with its controls under it.
  const [title, status, hours, added, actions] = wide
  const columns = !narrow ? wide : [{
    ...title,
    header: 'Game',
    renderCell: (e) => (
      <VStack gap={2}>
        {title.renderCell(e)}
        <HStack gap={2} align="center" wrap="wrap">
          {status.renderCell(e)}
          <HStack gap={1} align="center">
            <div style={{ width: 110 }}>{hours.renderCell(e)}</div>
            {/* The field's own label already says hours. */}
            <span aria-hidden="true"><Text color="secondary">hours</Text></span>
          </HStack>
        </HStack>
        <HStack gap={2} justify="between" align="center" wrap="wrap">
          <HStack gap={1}><Text color="secondary">Added</Text>{added.renderCell(e)}</HStack>
          {actions.renderCell(e)}
        </HStack>
      </VStack>
    ),
  }]

  return (
    <Page title="Your library" actions={<GamePicker />}
      description={user.is_demo ? 'This demo library is shared with other visitors and resets daily.' : 'Changes save as you make them.'}>
      <ErrorBanner error={error} />
      <Announce>{done}</Announce>
      <TabList value={tab} onChange={(t) => update({ tab: t === 'all' ? null : t })} hasDivider>
        <Tab value="all" label="All" endContent={<Badge label={String(entries.length)} />} />
        {STATUSES.map((s) => (
          <Tab key={s} value={s} label={capitalize(s)} endContent={<Badge label={String(count(s))} />} />
        ))}
      </TabList>
      <Loaded state={library} label="Loading your library">
        {() => (
          <Table data={shown} idKey="game_id" hasHover columns={columns}
            emptyState={<EmptyState title="Nothing here yet" description="Add a game from Discover or the search box above." isCompact />} />
        )}
      </Loaded>
    </Page>
  )
}
