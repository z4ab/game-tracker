import { Button } from '@astryxdesign/core/Button'
import { EmptyState } from '@astryxdesign/core/EmptyState'
import { HStack } from '@astryxdesign/core/HStack'
import { useLocation } from 'react-router'
import { useAuth } from '../auth.jsx'
import { loginPath } from '../format.js'

export function SignInPrompt({ title, description }) {
  const location = useLocation()
  const { config } = useAuth()
  return (
    <EmptyState title={title} description={description} isCompact headingLevel={2}
      actions={
        <HStack gap={2} justify="center" wrap="wrap">
          <Button label="Log in" variant="primary" href={loginPath(location)} />
          {config?.registration_enabled && <Button label="Create an account" href={loginPath(location, 'register')} />}
        </HStack>
      } />
  )
}
