import { Component, StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import AppRouter from './router/AppRouter.jsx'

class AppErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('OpenRx render failed', error, info)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <main className="app-error-boundary" role="alert">
        <h1>OpenRx could not display this page</h1>
        <p>Please return to the home page and try again.</p>
        {import.meta.env.DEV && <pre>{this.state.error.message}</pre>}
        <button type="button" onClick={() => window.location.assign('/')}>Return home</button>
      </main>
    )
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppErrorBoundary>
      <AppRouter />
    </AppErrorBoundary>
  </StrictMode>,
)
