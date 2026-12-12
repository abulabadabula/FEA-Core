import { useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Search, Wrench, X } from 'lucide-react';
import { Link } from 'wouter';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TOOLS, TOOL_SERIES } from './toolRegistry';
import { toolboxPath } from './projectChecks';

const TOOLS_PER_PAGE = 12;
const toolIndex = TOOLS.map(tool => {
  const category = TOOL_SERIES.find(series => series.id === tool.series)?.title ?? '';
  return { tool, category, keywords: `${tool.title} ${category} ${tool.description}`.toLowerCase() };
});

export function Toolbox({ projectId }: { projectId: string }) {
  const [activeSeries, setActiveSeries] = useState<(typeof TOOL_SERIES)[number]['id']>('loads');
  const [query, setQuery] = useState('');
  const searchInput = useRef<HTMLInputElement>(null);
  const [page, setPage] = useState(0);
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const searching = terms.length > 0;
  const matches = toolIndex.filter(({ tool, keywords }) => (
    searching ? terms.every(term => keywords.includes(term)) : tool.series === activeSeries
  ));
  const first = page * TOOLS_PER_PAGE;
  const visible = matches.slice(first, first + TOOLS_PER_PAGE);
  const moreThanOnePage = matches.length > TOOLS_PER_PAGE;

  function updateQuery(text: string) {
    setQuery(text);
    setPage(0);
  }

  return (
    <section id="toolbox" aria-labelledby="toolbox-heading" className="min-w-0 rounded-xl border border-border bg-card p-5">
      <h2 id="toolbox-heading" className="mb-4 flex items-center gap-2 font-semibold">
        <Wrench className="h-4 w-4 text-primary" aria-hidden="true" />
        Project Toolbox
      </h2>

      <div role="group" aria-label="Toolbox series" className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-2">
        {TOOL_SERIES.map((series) => {
          const active = !searching && activeSeries === series.id;
          return (
            <Button
              key={series.id}
              type="button"
              variant={active ? 'default' : 'outline'}
              size="sm"
              aria-pressed={active}
              aria-controls="toolbox-tools"
              className="h-auto min-h-9 justify-start whitespace-normal py-2 text-left"
              onClick={() => {
                setActiveSeries(series.id);
                updateQuery('');
              }}
            >
              {series.title}
            </Button>
          );
        })}
      </div>

      <div className="relative mt-4">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          ref={searchInput}
          type="search"
          aria-label="Search all tools"
          aria-controls="toolbox-tools"
          placeholder="Search all tools"
          className="pl-9 pr-10 [&::-webkit-search-cancel-button]:hidden"
          value={query}
          onChange={event => updateQuery(event.target.value)}
        />
        {query && (
          <Button type="button" variant="ghost" size="icon" aria-label="Clear search"
            className="absolute right-1 top-1/2 size-8 -translate-y-1/2" onClick={() => {
              updateQuery('');
              searchInput.current?.focus();
            }}>
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        )}
      </div>

      <div id="toolbox-tools" className="mt-3">
        {moreThanOnePage ? (
          <nav aria-label="Tool pages" className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <span role="status">{first + 1}–{first + visible.length} of {matches.length} tools</span>
            <div className="flex items-center gap-1">
              <Button type="button" variant="outline" size="icon" className="size-8" aria-label="Previous tools"
                disabled={first === 0} onClick={() => setPage(page - 1)}>
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              </Button>
              <Button type="button" variant="outline" size="icon" className="size-8" aria-label="Next tools"
                disabled={first + TOOLS_PER_PAGE >= matches.length} onClick={() => setPage(page + 1)}>
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
          </nav>
        ) : searching && matches.length > 0 && (
          <p role="status" className="mb-2 text-xs text-muted-foreground">
            {matches.length} {matches.length === 1 ? 'tool' : 'tools'} found
          </p>
        )}
        {visible.length === 0 ? (
          <p role="status" className="rounded-lg border border-dashed border-border p-4 text-sm text-muted-foreground">
            {searching ? 'No tools match your search.' : 'No tools are available in this series yet.'}
          </p>
        ) : (
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,9rem),1fr))] gap-2">
            {visible.map(({ tool, category }) => {
              const Icon = tool.icon;
              return (
                <li key={tool.id} className="min-w-0">
                  <Link
                    href={`${toolboxPath(projectId)}/tools/${tool.id}`}
                    title={tool.description}
                    className="flex h-full min-h-16 items-start gap-2 rounded-lg border border-border p-2.5 transition-colors hover:border-primary/40 hover:bg-muted/40 focus-visible:outline-2 focus-visible:outline-ring"
                  >
                    <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10">
                      <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
                    </span>
                    <span className="min-w-0 pt-1">
                      <span className="block break-words text-sm font-medium leading-tight">{tool.title}</span>
                      {searching && <span className="mt-1 block text-xs text-muted-foreground">{category}</span>}
                    </span>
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
