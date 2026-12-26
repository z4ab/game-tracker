import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { CheckboxInput } from '@astryxdesign/core/CheckboxInput'
import { Divider } from '@astryxdesign/core/Divider'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api.js'
import { useAuth } from '../auth.jsx'
import { ConfirmButton } from '../components/ConfirmButton.jsx'
import { Page } from '../components/Page.jsx'
import { Announce, ErrorBanner, Loaded } from '../components/status.jsx'
import { platformName } from '../format.js'
import { useAction, useLoad } from '../hooks.js'

const fieldStatus = (message) => (message ? { type: 'error', message } : undefined)

// PC, PlayStation 5 and 4, Xbox Series X|S and One, Switch and Switch 2, iOS, Android, Mac, Linux.
const POPULAR = [6, 167, 48, 169, 49, 130, 508, 39, 34, 14, 3]

// The saved platforms first, then the common ones, then the rest in the server's (name) order.
function groupPlatforms(platforms, saved) {
  const byId = new Map(platforms.map((p) => [p.platform_id, p]))
  const popular = POPULAR.map((id) => byId.get(id)).filter((p) => p && !saved.has(p.platform_id))
  return [
    ['Your platforms', platforms.filter((p) => saved.has(p.platform_id))],
    ['Popular', popular],
    ['All other platforms', platforms.filter((p) => !saved.has(p.platform_id) && !POPULAR.includes(p.platform_id))],
  ]
}

function PlatformForm({ platforms, initial }) {
  const [chosen, setChosen] = useState(() => new Set(initial))
  // Groups follow what is saved, not what is ticked, so no row moves under the pointer.
  const [saved, setSaved] = useState(() => new Set(initial))
  const [filter, setFilter] = useState('')
  const [done, setDone] = useState('')
  const { run, pending, error } = useAction()
  // Searching the full name too keeps "Windows" finding PC.
  const matches = (p) => p.name.toLowerCase().includes(filter.trim().toLowerCase())
  const groups = groupPlatforms(platforms, saved)
    .map(([name, list]) => [name, list.filter(matches)])
    .filter(([, list]) => list.length > 0)
  const shown = groups.reduce((n, [, list]) => n + list.length, 0)

  function toggle(id, on) {
    const next = new Set(chosen)
    if (on) next.add(id)
    else next.delete(id)
    setChosen(next)
    setDone('')
  }

  const save = () => run(async () => {
    setDone('')
    const stored = await api('/me/platforms', { method: 'PUT', body: { platform_ids: [...chosen] } })
    setChosen(new Set(stored.platform_ids))
    setSaved(new Set(stored.platform_ids))
    setDone('Platforms saved.')
  })

  return (
    <VStack gap={3}>
      <TextInput label="Search platforms" value={filter} onChange={setFilter} startIcon="search" hasClear width="min(320px, 100%)" />
      <div role="status"><Text color="secondary">{`${chosen.size} selected · ${shown} shown`}</Text></div>
      <div role="group" aria-label="Platforms" style={{ maxHeight: 320, overflowY: 'auto', padding: 8 }}>
        <VStack gap={4}>
          {groups.map(([name, list]) => (
            <div key={name} role="group" aria-label={name}>
              <VStack gap={2}>
                <Heading level={3}>{name}</Heading>
                {list.map((p) => (
                  <CheckboxInput key={p.platform_id} label={platformName(p.name)} value={chosen.has(p.platform_id)}
                    onChange={(on) => toggle(p.platform_id, on)} />
                ))}
              </VStack>
            </div>
          ))}
          {shown === 0 && <Text color="secondary">No platform matches.</Text>}
        </VStack>
      </div>
      <HStack><Button label="Save platforms" variant="primary" isLoading={pending} onClick={save} /></HStack>
      <ErrorBanner error={error} />
      <Announce>{done}</Announce>
    </VStack>
  )
}

function Platforms() {
  const state = useLoad('settings-platforms', async (signal) => {
    const [platforms, mine] = await Promise.all([api('/platforms', { signal }), api('/me/platforms', { signal })])
    return { platforms, initial: mine.platform_ids }
  })
  return (
    <VStack gap={3}>
      <Heading level={2}>Your platforms</Heading>
      <Text color="secondary">“For you” on the Upcoming page uses these.</Text>
      <Loaded state={state} label="Loading platforms">{(data) => <PlatformForm {...data} />}</Loaded>
    </VStack>
  )
}

const EMPTY = { current: '', next: '', confirm: '' }

function validatePassword({ current, next, confirm }) {
  const fields = {}
  if (!current) fields.current_password = 'Enter your current password.'
  if (next.length < 8 || next.length > 128) fields.new_password = 'Use 8 to 128 characters.'
  else if (next !== confirm) fields.confirm = 'The new passwords do not match.'
  return fields
}

function Password({ username }) {
  const [values, setValues] = useState(EMPTY)
  const [invalid, setInvalid] = useState({})
  const [done, setDone] = useState('')
  const { run, pending, error } = useAction()
  const errors = { ...error?.fields, ...invalid }
  const set = (name) => (value) => setValues((v) => ({ ...v, [name]: value }))

  function submit(event) {
    event.preventDefault()
    const problems = validatePassword(values)
    setInvalid(problems)
    setDone('')
    if (Object.keys(problems).length) return
    run(async () => {
      await api('/auth/password', { method: 'POST', body: { current_password: values.current, new_password: values.next } })
      setValues(EMPTY)
      setDone('Password changed. Your other sessions have been logged out.')
    })
  }

  return (
    <VStack gap={3} width="min(360px, 100%)">
      <Heading level={2}>Change password</Heading>
      <form noValidate onSubmit={submit}>
        <VStack gap={3}>
          {/* Tells password managers which account this is. */}
          <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
          <TextInput label="Current password" type="password" autoComplete="current-password" value={values.current}
            onChange={set('current')} status={fieldStatus(errors.current_password)} />
          <TextInput label="New password" type="password" autoComplete="new-password" value={values.next}
            onChange={set('next')} status={fieldStatus(errors.new_password)} description="At least 8 characters." />
          <TextInput label="Repeat new password" type="password" autoComplete="new-password" value={values.confirm}
            onChange={set('confirm')} status={fieldStatus(errors.confirm)} />
          <ErrorBanner error={error} />
          <HStack><Button type="submit" label="Change password" isLoading={pending} /></HStack>
          <Announce>{done}</Announce>
        </VStack>
      </form>
    </VStack>
  )
}

function DeleteAccount() {
  const { signedOut } = useAuth()
  const navigate = useNavigate()
  const [password, setPassword] = useState('')
  const [missing, setMissing] = useState(false)
  const { run, pending, error } = useAction()

  const remove = () => run(async () => {
    await api('/me', { method: 'DELETE', body: { password } })
    navigate('/', { replace: true })
    signedOut()
  })

  const button = { label: 'Delete account', variant: 'destructive', isLoading: pending }

  return (
    <VStack gap={3} width="min(360px, 100%)">
      <Heading level={2}>Delete account</Heading>
      <Text color="secondary">Removes your account, library and reviews for good.</Text>
      <TextInput label="Password to confirm deletion" type="password" autoComplete="current-password" value={password}
        onChange={(v) => { setPassword(v); setMissing(false) }}
        status={fieldStatus(missing ? 'Enter your password.' : error?.fields.password)} />
      <HStack>
        {password
          ? <ConfirmButton {...button} title="Delete your account?" actionLabel="Delete for good" onConfirm={remove}
              description="Your library and reviews are deleted too. This cannot be undone." />
          : <Button {...button} onClick={() => setMissing(true)} />}
      </HStack>
      <ErrorBanner error={error} />
    </VStack>
  )
}

export function Settings({ user }) {
  return (
    <Page title="Settings" description={`Signed in as ${user.username}.`}>
      <Platforms />
      <Divider />
      {user.is_demo
        ? <Banner status="info" title="This is the shared demo account" collapsible={false}
            description="Its password cannot be changed and it cannot be deleted. Its library and platforms reset daily." />
        : (
          <>
            <Password username={user.username} />
            <Divider />
            <DeleteAccount />
          </>
        )}
    </Page>
  )
}
