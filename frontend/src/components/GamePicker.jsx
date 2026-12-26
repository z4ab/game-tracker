import { Typeahead } from '@astryxdesign/core/Typeahead'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api.js'

export function GamePicker() {
  const navigate = useNavigate()
  const [failure, setFailure] = useState(null)
  const [source] = useState(() => ({
    search: async (q) => {
      try {
        const games = await api(`/games?${new URLSearchParams({ q: q.trim(), limit: 10 })}`)
        setFailure(null)
        return games.map((g) => ({ id: String(g.game_id), label: g.year ? `${g.title} (${g.year})` : g.title }))
      } catch (error) {
        setFailure(error.message)
        return []
      }
    },
    bootstrap: () => [],
  }))
  return (
    <Typeahead label="Add a game" isLabelHidden placeholder="Add a game…" startIcon="search"
      searchSource={source} value={null} width="min(300px, 100%)"
      status={failure ? { type: 'error', message: failure } : undefined}
      onChange={(game) => { if (game) navigate(`/games/${game.id}`) }} />
  )
}
