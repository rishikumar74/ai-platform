import { Bot, CheckSquare, FileSearch, BarChart3 } from 'lucide-react'

export default function AuthSide() {
  return (
    <div className="auth-side">
      <div className="brand" style={{ padding: 0 }}>
        <div className="brand-mark">N</div>
        <div>
          <div className="brand-name">Nexus</div>
          <div className="brand-sub">Unified AI Workspace</div>
        </div>
      </div>
      <div>
        <h1>Plan work, search your documents and automate workflows in one place.</h1>
        <p className="lead">An AI-driven framework for intelligent task management, knowledge retrieval and workflow automation.</p>
        <div className="auth-features">
          <div className="auth-feature">
            <div className="ic"><CheckSquare size={17} /></div>
            <div><div className="t">Intelligent tasks</div><div className="d">Break big goals into actionable subtasks.</div></div>
          </div>
          <div className="auth-feature">
            <div className="ic"><FileSearch size={17} /></div>
            <div><div className="t">Ask your documents</div><div className="d">Answers grounded in your PDFs, DOCX and notes, with sources.</div></div>
          </div>
          <div className="auth-feature">
            <div className="ic accent"><Bot size={17} /></div>
            <div><div className="t">Workflow agent</div><div className="d">Understands a goal, plans the steps and uses your data.</div></div>
          </div>
          <div className="auth-feature">
            <div className="ic"><BarChart3 size={17} /></div>
            <div><div className="t">Analytics</div><div className="d">Track progress, deadlines and AI usage.</div></div>
          </div>
        </div>
      </div>
      <div className="small" style={{ color: '#6b6b6b' }}>Final year major project</div>
    </div>
  )
}
