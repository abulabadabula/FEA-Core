import { useEffect, useState } from 'react';
import { Link } from 'wouter';
import { ArrowLeft } from 'lucide-react';

import { useAuth } from '@/contexts/AuthContext';
import { apiProjects } from '@/lib/backend/config';
import { ProjectToolRun } from './ProjectToolRun';
import { formatCheckNumber, getCheck, listChecks, projectPath, type SavedCheck } from './projectChecks';
import { getTool } from './toolRegistry';

interface Props { projectId: string; toolId?: string; checkNumber?: string }

export default function ToolPage(props: Props) {
  const { user, tenantId, profile } = useAuth();
  const scope = JSON.stringify([profile, tenantId, user?.id, props.projectId, props.toolId, props.checkNumber]);
  return <ProjectToolPage key={scope} {...props} />;
}

function ProjectToolPage({ projectId, toolId, checkNumber }: Props) {
  const { api } = useAuth();
  const [loaded, setLoaded] = useState<{ name: string; canCreate: boolean; check?: SavedCheck }>();
  const [error, setError] = useState('');
  const invalid = checkNumber !== undefined
    ? !/^[1-9]\d{0,9}$/.test(checkNumber) || Number(checkNumber) > 2_147_483_647
    : !getTool(toolId);
  const tool = getTool(loaded?.check?.tool_id ?? toolId);

  useEffect(() => {
    if (!apiProjects || invalid) return;
    const controller = new AbortController();
    const { signal } = controller;
    void (async () => {
      try {
        const [page, check] = await Promise.all([
          listChecks(api, projectId, signal, undefined, 1),
          checkNumber ? getCheck(api, projectId, Number(checkNumber), signal) : undefined,
        ]);
        if (!signal.aborted) setLoaded({ name: page.project_name, canCreate: page.can_create, check });
      } catch (reason) {
        if (!signal.aborted) setError(reason instanceof Error ? reason.message : 'Could not open the project tool.');
      }
    })();
    return () => controller.abort();
  }, [api, projectId, checkNumber, invalid]);

  return <div className="sx-page">
    <header className="sx-page-header h-auto min-h-10 flex-wrap py-2">
      <Link href={projectPath(projectId)} className="sx-btn"><ArrowLeft size={13} aria-hidden="true" />Back to Project</Link>
      <h1 className="sx-page-title">{tool?.title ?? 'Project check'}</h1>
      {loaded && <span className="sx-page-subtitle">{loaded.name}
        {loaded.check && ` · ${formatCheckNumber(loaded.check.number)}`}
      </span>}
    </header>
    <main className="sx-page-body sx-root">
      {!apiProjects ? <p role="alert">This project must use the FEA project API to save checks.</p>
        : invalid ? <p role="alert">This project tool or check number is invalid.</p>
        : error ? <p role="alert" className="sx-error">{error}</p>
        : !loaded ? <p role="status">Opening project tool…</p>
        : !tool ? <p role="alert">The calculator for this saved check is unavailable.</p>
        : !loaded.canCreate && !loaded.check ? <p role="alert">You can view this project's saved checks.</p>
        : <ProjectToolRun projectId={projectId} projectName={loaded.name} tool={tool} previous={loaded.check} canCreate={loaded.canCreate} />}
    </main>
  </div>;
}
