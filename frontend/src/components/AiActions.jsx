import { useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { docApi, errorMessage, goalApi, intelApi, taskApi } from '../api/client'
import { useToast } from '../context/ToastContext'
import Modal from './Modal'
import BreakdownModal from './BreakdownModal'
import { ProposalCard } from './Intel'

/**
 * Runs the action attached to an AI recommendation / command-center button. Anything that would
 * change data first produces a proposal, shown here for approval.
 */
export default function useAiActions(onChanged) {
  const toast = useToast()
  const navigate = useNavigate()
  const [modal, setModal] = useState(null) // {type:'proposal', plan} | {type:'breakdown', title}
  const [busy, setBusy] = useState(false)

  const propose = async (fn) => {
    setBusy(true)
    try {
      const plan = await fn()
      setModal({ type: 'proposal', plan })
    } catch (err) {
      toast.error(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  const run = useCallback(async (action) => {
    if (!action) return
    switch (action.type) {
      case 'daily_plan':
      case 'regenerate_daily':
        return navigate('/planner')
      case 'what_if':
        return navigate('/what-if')
      case 'open_tasks':
        return navigate('/tasks')
      case 'ask':
        return navigate('/agent')
      case 'start_task':
        try {
          const t = await taskApi.start(action.task_id)
          toast.success(`Started "${t.title}"`)
          onChanged?.()
        } catch (err) {
          toast.error(errorMessage(err))
        }
        return null
      case 'replan_goal':
        return propose(() => goalApi.replan(action.goal_id))
      case 'goal_plan':
        return propose(() => goalApi.executionPlan(action.goal_id))
      case 'doc_tasks':
        return propose(() => docApi.plan(action.document_id))
      case 'propose_reschedule':
        return propose(() => intelApi.coachReschedule())
      case 'breakdown':
        return setModal({ type: 'breakdown', title: action.title || '' })
      default:
        return null
    }
  }, [navigate, onChanged, toast]) // eslint-disable-line react-hooks/exhaustive-deps

  const element = (
    <>
      {modal?.type === 'proposal' && (
        <Modal wide title="Review the AI proposal" onClose={() => setModal(null)}>
          <ProposalCard plan={modal.plan} onDone={() => { onChanged?.(); setTimeout(() => setModal(null), 900) }} />
        </Modal>
      )}
      {modal?.type === 'breakdown' && (
        <BreakdownModal initialGoal={modal.title} onClose={() => setModal(null)} onSaved={() => { setModal(null); toast.success('AI plan saved to your tasks'); onChanged?.() }} />
      )}
    </>
  )
  return { run, element, busy }
}
