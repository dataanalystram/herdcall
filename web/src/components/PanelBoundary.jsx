import { Component } from 'react'

/** One broken panel never blanks the page: it shows a short note and the rest of the dashboard keeps working. */
export default class PanelBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error) {
    // keep a trace for whoever opens the console; never rethrow
    console.error(`[HerdCall] ${this.props.name || 'panel'} failed to draw:`, error)
  }

  componentDidUpdate(prev) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    if (this.props.fallback) return this.props.fallback
    return (
      <section role="alert" className="rounded-[6px] border border-rust/40 bg-paper p-4 text-sm" data-testid="panel-error">
        <p className="font-semibold">The {this.props.name || 'panel'} couldn't be drawn.</p>
        <p className="mt-1 text-ink-2">Your records are safe on the server. Reload the page, or use “Reset my demo herd” at the top.</p>
      </section>
    )
  }
}
