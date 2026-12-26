import { Typeahead } from '@astryxdesign/core/Typeahead'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api.js'

export function GamePicker() {
  const navigate = useNavigate()
  const [failure, setFailure] = useState(null)
  const latest = useRef(0)
  const [source] = useState(() => ({
    search: async (q) => {
      // Only the newest search says whether there is a problem: answers can arrive out of order.
      const mine = ++latest.current
      try {
        const games = await api(`/games?${new URLSearchParams({ q: q.trim(), limit: 10 })}`)
        if (mine === latest.current) setFailure(null)
        return games.map((g) => ({ id: String(g.game_id), label: g.year ? `${g.title} (${g.year})` : g.title }))
      } catch (error) {
        if (mine === latest.current) setFailure(error.message)
        return []
      }
    },
    bootstrap: () => [],
  }))
  return (
    <Typeahead label="Add a game" isLabelHidden placeholder="Add a game…" startIcon="search"
      searchSource={source} value={null} width="min(300px, 100%)"
      status={failure ? { type: 'error', message: failure } : undefined}
      // Otherwise the open list would say there are no such games.
      emptySearchText={failure ?? undefined}
      onChange={(game) => { if (game) navigate(`/games/${game.id}`) }} />
  )
}
