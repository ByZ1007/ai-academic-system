import { useEffect, useRef } from 'react'
import { useWorkflowStore } from '../store/workflowStore'

/**
 * Auto-scroll to and highlight a regenerated module on the current page.
 * Pass the module element IDs that this page contains.
 */
export function useRegenerationHighlight(
  stage: number,
  moduleIds: Record<string, string>, // module name → DOM element id
) {
  const regeneratedModule = useWorkflowStore((s) => s.regeneratedModule)
  const setRegeneratedModule = useWorkflowStore((s) => s.setRegeneratedModule)
  const clearedRef = useRef(false)

  useEffect(() => {
    if (!regeneratedModule || clearedRef.current) return
    if (regeneratedModule.stage !== stage) return

    // Find matching module ID
    const targetId = moduleIds[regeneratedModule.module]
    if (!targetId) return

    // Small delay to let React finish rendering
    const timer = setTimeout(() => {
      const el = document.getElementById(targetId)
      if (el) {
        // Add highlight animation class
        el.classList.add('regeneration-highlight')
        // Scroll to element with offset
        el.scrollIntoView({ behavior: 'smooth', block: 'center' })
        // Remove highlight after animation
        setTimeout(() => {
          el.classList.remove('regeneration-highlight')
        }, 2500)
      }
      // Clear the flag
      setRegeneratedModule(null)
      clearedRef.current = true
    }, 300)

    return () => clearTimeout(timer)
  }, [regeneratedModule, stage, moduleIds, setRegeneratedModule])

  // Reset when navigating away and back
  useEffect(() => {
    return () => { clearedRef.current = false }
  }, [])
}
