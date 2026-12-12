import { useState } from 'react';
import { ArrowUpRight, Wrench } from 'lucide-react';
import { Link } from 'wouter';

import { Button } from '@/components/ui/button';
import { TOOLS, TOOL_SERIES } from './toolRegistry';
import { toolboxPath } from './projectChecks';

export function Toolbox({ projectId }: { projectId: string }) {
  const [activeSeries, setActiveSeries] = useState<(typeof TOOL_SERIES)[number]['id']>('loads');
  const tools = TOOLS.filter((tool) => tool.series === activeSeries);

  return (
    <section id="toolbox" aria-labelledby="toolbox-heading" className="rounded-xl border border-border bg-card p-5">
      <div className="mb-4">
        <h2 id="toolbox-heading" className="flex items-center gap-2 font-semibold">
          <Wrench className="h-4 w-4 text-primary" aria-hidden="true" />
          Toolbox
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">Browse browser-based engineering tools by series.</p>
      </div>

      <div role="group" aria-label="Toolbox series" className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-2">
        {TOOL_SERIES.map((series) => (
          <Button
            key={series.id}
            type="button"
            variant={activeSeries === series.id ? 'default' : 'outline'}
            size="sm"
            aria-pressed={activeSeries === series.id}
            aria-controls="toolbox-tools"
            className="h-auto min-h-9 justify-start whitespace-normal py-2 text-left"
            onClick={() => setActiveSeries(series.id)}
          >
            {series.title}
          </Button>
        ))}
      </div>

      <div id="toolbox-tools" className="mt-4 border-t border-border pt-4">
        {tools.length === 0 ? (
          <p role="status" className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
            No tools are available in this series yet.
          </p>
        ) : (
          <ul className="space-y-2">
            {tools.map((tool) => {
              const Icon = tool.icon;

              return (
                <li key={tool.id}>
                  <Link
                    href={`${toolboxPath(projectId)}/tools/${tool.id}`}
                    className="flex items-start gap-3 rounded-lg border border-border p-3 transition-colors hover:border-primary/40 hover:bg-muted/40 focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10">
                      <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium">{tool.title}</span>
                      <span className="mt-0.5 block text-xs leading-relaxed text-muted-foreground">{tool.description}</span>
                    </span>
                    <ArrowUpRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
