import { Link } from 'wouter';
import { Wrench } from 'lucide-react';

import { TOOLS } from './toolRegistry';

export function Toolbox() {
  return (
    <section className="mb-8" aria-labelledby="toolbox-heading">
      <h2 id="toolbox-heading" className="mb-3 flex items-center gap-2 font-medium">
        <Wrench className="h-4 w-4 text-primary" aria-hidden="true" />
        Toolbox
      </h2>

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
        {TOOLS.map((tool) => {
          const Icon = tool.icon;

          return (
            <Link
              key={tool.id}
              href={`/tools/${tool.id}`}
              className="flex items-center gap-3 rounded-lg border border-border bg-card p-3 transition-colors hover:border-primary/40 focus-visible:outline-2 focus-visible:outline-ring"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10">
                <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-medium">{tool.title}</span>
                <span className="block text-xs text-muted-foreground">
                  {tool.description}
                </span>
              </span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
