import { Suspense } from 'react';
import { Link, useRoute } from 'wouter';
import { ArrowLeft } from 'lucide-react';

import { useAuth } from '@/contexts/AuthContext';
import { getTool } from './toolRegistry';
import '@/styles/spreadsheet-ui/index.css';

export default function ToolPage() {
  const [, params] = useRoute('/tools/:toolId');
  const { user, profile, tenantId } = useAuth();
  const tool = getTool(params?.toolId);
  const storageKey = JSON.stringify(['toolbox.v1', profile, tenantId, user?.id, tool?.id]);

  return (
    <div className="sx-page">
      <header className="sx-page-header">
        <Link href="/projects" className="sx-btn">
          <ArrowLeft size={13} aria-hidden="true" />
          Back to Projects
        </Link>
        <h1 className="sx-page-title">{tool ? tool.title : 'Tool not found'}</h1>
        {tool && <span className="sx-page-subtitle">Toolbox</span>}
      </header>

      <main className="sx-page-body sx-root">
        {tool ? (
          <Suspense fallback={<p className="sx-note" role="status">Loading…</p>}>
            <tool.component key={storageKey} storageKey={storageKey} />
          </Suspense>
        ) : (
          <p className="sx-note sx-error">
            There is no tool called “{params?.toolId}”. Go back and pick one from the toolbox.
          </p>
        )}
      </main>
    </div>
  );
}
