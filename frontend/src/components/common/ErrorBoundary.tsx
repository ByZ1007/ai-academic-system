import { Component, type ReactNode } from 'react'

interface Props {
  children: ReactNode
  fallback?: ReactNode
}

interface State {
  hasError: boolean
  error?: Error
  errorInfo?: string
}

export default class ErrorBoundary extends Component<Props, State> {
  constructor(props: Props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, error }
  }

  componentDidCatch(error: Error, errorInfo: any) {
    console.error('[ErrorBoundary]', error, errorInfo)
    this.setState({ errorInfo: errorInfo?.componentStack || '' })
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) return this.props.fallback
      return (
        <div className="min-h-[200px] flex items-center justify-center">
          <div className="text-center p-8 max-w-lg">
            <div className="text-3xl mb-3">⚠</div>
            <h2 className="text-lg font-semibold text-gray-800 mb-2">页面出现错误</h2>
            <p className="text-sm text-gray-500 mb-2">
              {this.state.error?.message || '未知错误'}
            </p>
            {this.state.errorInfo && (
              <details className="mb-4">
                <summary className="text-xs text-gray-400 cursor-pointer hover:text-gray-600">组件调用栈</summary>
                <pre className="text-left text-[10px] text-gray-500 mt-2 p-2 bg-gray-50 rounded-lg overflow-auto max-h-32">
                  {this.state.errorInfo}
                </pre>
              </details>
            )}
            <button
              onClick={() => {
                this.setState({ hasError: false, error: undefined, errorInfo: '' })
                window.location.reload()
              }}
              className="px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
            >
              刷新页面
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
