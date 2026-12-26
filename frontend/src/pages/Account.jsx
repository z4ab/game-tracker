import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { Link } from '@astryxdesign/core/Link'
import { Text } from '@astryxdesign/core/Text'
import { TextInput } from '@astryxdesign/core/TextInput'
import { VStack } from '@astryxdesign/core/VStack'
import { useState } from 'react'
import { Navigate, useSearchParams } from 'react-router'
import { useAuth } from '../auth.jsx'
import { Page } from '../components/Page.jsx'
import { ErrorBanner } from '../components/status.jsx'
import { safeNext } from '../format.js'
import { useAction } from '../hooks.js'

const fieldStatus = (message) => (message ? { type: 'error', message } : undefined)

// Login only asks that both are filled in: the rules belong to new accounts.
function validate(isNew, username, password) {
  const fields = {}
  if (!isNew) {
    if (!username) fields.username = 'Enter your username.'
    if (!password) fields.password = 'Enter your password.'
    return fields
  }
  if (!/^[A-Za-z0-9_]{3,30}$/.test(username)) fields.username = 'Use 3 to 30 letters, digits or underscores.'
  if (password.length < 8 || password.length > 128) fields.password = 'Use 8 to 128 characters.'
  return fields
}

// Log in and register share everything but their rules.
function Account({ isNew }) {
  const { user, config, configError, retry, login, register, demo } = useAuth()
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const { run, pending, error } = useAction()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [invalid, setInvalid] = useState({})

  // Also how a successful submit leaves this page.
  if (user) return <Navigate to={next} replace />

  const closed = isNew && config && !config.registration_enabled
  const errors = { ...error?.fields, ...invalid }
  const other = `/${isNew ? 'login' : 'register'}?next=${encodeURIComponent(next)}`

  function submit(event) {
    event.preventDefault()
    const problems = validate(isNew, username, password)
    setInvalid(problems)
    if (Object.keys(problems).length === 0) run(() => (isNew ? register : login)(username, password))
  }

  return (
    <Page title={isNew ? 'Create an account' : 'Log in'}>
      <VStack gap={4} width="min(360px, 100%)">
        {next !== '/' && <Text color="secondary">Log in or create an account to continue.</Text>}
        {closed
          ? (
            <>
              <Banner status="info" title="Registration is closed" collapsible={false} />
              {/* The demo button can fail too, and the form that shows errors is not here. */}
              <ErrorBanner error={error} />
            </>
          )
          : (
            <form noValidate onSubmit={submit}>
              <VStack gap={3}>
                <TextInput label="Username" htmlName="username" autoComplete="username" autoCapitalize="none"
                  hasSpellCheck={false} value={username} onChange={setUsername} status={fieldStatus(errors.username)}
                  description={isNew ? '3 to 30 letters, digits or underscores.' : undefined} />
                <TextInput label="Password" type="password" htmlName="password" value={password} onChange={setPassword}
                  autoComplete={isNew ? 'new-password' : 'current-password'} status={fieldStatus(errors.password)}
                  description={isNew ? 'At least 8 characters.' : undefined} />
                <ErrorBanner error={error} />
                <Button type="submit" label={isNew ? 'Create account' : 'Log in'} variant="primary" isLoading={pending} />
              </VStack>
            </form>
          )}
        <ErrorBanner error={configError} onRetry={retry} />
        {config?.demo_enabled && (
          <VStack gap={1}>
            <Button label="Try the demo account" isLoading={pending} onClick={() => { setInvalid({}); run(demo) }} />
            <Text type="supporting" color="secondary">No sign-up needed. The demo is shared and cannot post reviews.</Text>
          </VStack>
        )}
        {isNew
          ? <Text>Already have an account? <Link href={other}>Log in</Link></Text>
          : config?.registration_enabled && <Text>New here? <Link href={other}>Create an account</Link></Text>}
      </VStack>
    </Page>
  )
}

export const Login = () => <Account key="login" isNew={false} />
export const Register = () => <Account key="register" isNew />
