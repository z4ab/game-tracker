import { AppShell } from '@astryxdesign/core/AppShell'
import { Button } from '@astryxdesign/core/Button'
import { Icon } from '@astryxdesign/core/Icon'
import { LinkProvider } from '@astryxdesign/core/Link'
import { SideNav, SideNavHeading, SideNavItem, SideNavSection } from '@astryxdesign/core/SideNav'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { CalendarClock, Compass, Gamepad2, Library as LibraryIcon, Settings as SettingsIcon, Trophy } from 'lucide-react'
import { Suspense, useEffect, useRef, useState } from 'react'
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router'
import { api } from './api.js'
import { useAuth } from './auth.jsx'
import { ErrorBoundary, lazyPage } from './components/ErrorBoundary.jsx'
import { RequireUser } from './components/RequireUser.jsx'
import { ErrorBanner, Loading } from './components/status.jsx'
import { loginPath } from './format.js'
import { useAction } from './hooks.js'
import { Discover } from './pages/Discover.jsx'
import { NotFound } from './pages/NotFound.jsx'

// Discover is the front page, so it ships with the app. The others load when first opened.
const account = () => import('./pages/Account.jsx')
const Login = lazyPage(account, 'Login')
const Register = lazyPage(account, 'Register')
const Game = lazyPage(() => import('./pages/Game.jsx'), 'Game')
const Library = lazyPage(() => import('./pages/Library.jsx'), 'Library')
const Settings = lazyPage(() => import('./pages/Settings.jsx'), 'Settings')
const TopRated = lazyPage(() => import('./pages/TopRated.jsx'), 'TopRated')
const Upcoming = lazyPage(() => import('./pages/Upcoming.jsx'), 'Upcoming')

// Lets the design system's links navigate without reloading the page.
function RouterLink({ href, ...props }) {
  if (!href?.startsWith('/')) return <a href={href} {...props} />
  return <Link to={href} {...props} />
}

function AccountMenu() {
  const { user, error, retry, signedOut } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const logout = useAction()

  if (error) return <ErrorBanner error={error} onRetry={retry} />
  if (user === undefined) return null
  if (!user) {
    // On the login pages, keep where the visitor was originally headed.
    const here = /^\/(login|register)$/.test(location.pathname)
    return (
      <VStack gap={2} padding={2}>
        <Button label="Log in" variant="primary" href={here ? `/login${location.search}` : loginPath(location)} />
      </VStack>
    )
  }

  const logOut = () => logout.run(async () => {
    await api('/auth/logout', { method: 'POST' })
    navigate('/')
    signedOut()
  })

  return (
    <VStack gap={2} padding={2}>
      <Text type="supporting" color="secondary">Signed in as {user.username}</Text>
      <Button label="Log out" isLoading={logout.pending} onClick={logOut} />
      <ErrorBanner error={logout.error} />
    </VStack>
  )
}

// After moving to another page, put focus on its heading so keyboard and screen reader
// users start there. Changes to the query string (filters, paging) keep focus where it is.
function useFocusOnNavigation(pathname) {
  const previous = useRef(pathname)
  useEffect(() => {
    if (previous.current === pathname) return undefined
    previous.current = pathname
    const focus = () => {
      const heading = document.querySelector('[role="main"] h1, main h1')
      if (!heading) return
      heading.tabIndex = -1
      heading.focus()
    }
    if (!document.querySelector('dialog[open]')) {
      focus()
      return undefined
    }
    // The mobile menu is still open: the page behind it cannot take focus, and the menu hands
    // focus back to its button as it closes. So wait until it has closed.
    let timer
    const wait = (triesLeft) => {
      timer = setTimeout(() => {
        if (document.querySelector('dialog[open]') && triesLeft > 0) wait(triesLeft - 1)
        else timer = setTimeout(focus, 100)
      }, 100)
    }
    wait(20)
    return () => clearTimeout(timer)
  }, [pathname])
}

// Its effect runs only once the page beside it has loaded, so there is a heading to focus.
function Arrived({ pathname, onArrive }) {
  useEffect(() => onArrive(pathname), [pathname, onArrive])
  return null
}

export default function App() {
  const { pathname } = useLocation()
  const [arrived, setArrived] = useState(pathname)
  useFocusOnNavigation(arrived)

  const item = (path, label, icon) => (
    <SideNavItem label={label} icon={icon} href={path} isSelected={pathname === path} />
  )
  const forUser = (title, Component) => (
    <RequireUser title={title}>{(user) => <Component user={user} />}</RequireUser>
  )

  const sideNav = (
    <SideNav header={<SideNavHeading heading="Game Tracker" headingHref="/" icon={<Icon icon={Gamepad2} />} />}
      footer={<AccountMenu />}>
      <SideNavSection title="Browse">
        {item('/', 'Discover', Compass)}
        {item('/upcoming', 'Upcoming', CalendarClock)}
        {item('/top', 'Top rated', Trophy)}
      </SideNavSection>
      <SideNavSection title="You">
        {item('/library', 'Library', LibraryIcon)}
        {item('/settings', 'Settings', SettingsIcon)}
      </SideNavSection>
    </SideNav>
  )

  return (
    <LinkProvider component={RouterLink}>
      <AppShell sideNav={sideNav}>
        {/* The key gives each page a fresh boundary: it shows the loading state rather than
            leaving the old page up, and an error does not follow to the next page. */}
        <Suspense key={pathname} fallback={<Loading />}>
          <ErrorBoundary>
            <Routes>
              <Route path="/" element={<Discover />} />
              <Route path="/upcoming" element={<Upcoming />} />
              <Route path="/top" element={<TopRated />} />
              <Route path="/library" element={forUser('Your library', Library)} />
              <Route path="/settings" element={forUser('Settings', Settings)} />
              <Route path="/games/:id" element={<Game />} />
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </ErrorBoundary>
          <Arrived pathname={pathname} onArrive={setArrived} />
        </Suspense>
      </AppShell>
    </LinkProvider>
  )
}
