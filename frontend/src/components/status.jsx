import { Banner } from '@astryxdesign/core/Banner'
import { Button } from '@astryxdesign/core/Button'
import { HStack } from '@astryxdesign/core/HStack'
import { Spinner } from '@astryxdesign/core/Spinner'

// role="alert" makes screen readers read an error as soon as it appears.
export const ErrorBanner = ({ error, onRetry, retryLabel = 'Try again' }) => error && (
  <Banner status="error" role="alert" title={error.message ?? error} collapsible={false}
    endContent={onRetry && <Button label={retryLabel} size="sm" onClick={onRetry} />} />
)

export const Loading = ({ label = 'Loading' }) => (
  <HStack justify="center" padding={6}><Spinner aria-label={label} /></HStack>
)

// Loading, then error with retry, then the content for the loaded data.
export function Loaded({ state, label, children }) {
  if (state.error) return <ErrorBanner error={state.error} onRetry={state.reload} />
  if (state.data === undefined) return <Loading label={label} />
  return children(state.data)
}

// Always in the page, so that text put into it is announced.
export const Announce = ({ children }) => <div role="status">{children}</div>
