import { Component, lazy } from 'react'
import { Page } from './Page.jsx'
import { ErrorBanner } from './status.jsx'

class PageLoadError extends Error {}

// A page whose code is fetched the first time it is opened. `name` is the module's export.
export const lazyPage = (load, name) => lazy(() => load().then(
  (module) => ({ default: module[name] }),
  (cause) => { throw new PageLoadError(`Could not load ${name}`, { cause }) },
))

// Shows a message instead of a blank page when something below it fails to render.
export class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    // After a new deployment the old page files are gone; only a reload gets the new ones.
    const message = error instanceof PageLoadError
      ? 'The app may have been updated, or the connection dropped. Reload to continue.'
      : 'Reload to try again.'
    return (
      <Page title={error instanceof PageLoadError ? 'This page could not be loaded' : 'Something went wrong'}>
        <ErrorBanner error={message} onRetry={() => window.location.reload()} retryLabel="Reload" />
      </Page>
    )
  }
}
