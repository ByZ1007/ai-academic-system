import { useEffect, useRef } from 'react'
import { useDashboardStore } from '../store/dashboardStore'

export function useWebSocket(sessionId: string | null) {
  const wsRef = useRef<WebSocket | null>(null)
  const addEvent = useDashboardStore((s) => s.addEvent)

  useEffect(() => {
    if (!sessionId) return
    useDashboardStore.getState().setSession(sessionId)
    let disposed = false
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined

    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const wsUrl = `${protocol}://${window.location.host}/ws/${sessionId}`

    const connect = () => {
      if (disposed) return
      const ws = new WebSocket(wsUrl)
      wsRef.current = ws

      ws.onmessage = (event) => {
        if (disposed) return
        try {
          const data = JSON.parse(event.data)
          addEvent(data)
        } catch {
          // ignore non-JSON messages
        }
      }

      ws.onclose = () => {
        // 5 秒后重连
        if (!disposed) reconnectTimer = setTimeout(connect, 5000)
      }
    }

    connect()

    return () => {
      disposed = true
      clearTimeout(reconnectTimer)
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }
    }
  }, [sessionId, addEvent])
}
