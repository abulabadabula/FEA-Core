import { useMemo, useState, type ReactNode } from 'react';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { CATALOG_REGION_KEY, setCatalogRegion } from '@/app/store/slices/uiSlice';
import { CATALOG_REGIONS, MATERIAL_FAMILIES, type CatalogRegion, type CatalogSource, type MaterialFamily } from '@/core/catalog/catalogTypes';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export const catalogSelectStyle = 'mt-1 h-9 w-full rounded-md border bg-background px-2 text-sm';

export function CatalogRegionSelect() {
  const region = useAppSelector(state => state.ui.catalogRegion);
  const dispatch = useAppDispatch();
  return <label className="block text-xs font-medium">
    Standards region
    <select className={catalogSelectStyle} value={region} onChange={event => {
      const next = event.target.value as CatalogRegion;
      dispatch(setCatalogRegion(next));
      try { localStorage.setItem(CATALOG_REGION_KEY, next); } catch { /* Use in-memory preference. */ }
    }}>
      {Object.entries(CATALOG_REGIONS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
    </select>
  </label>;
}

export function CatalogSourceLink({ source }: { source: CatalogSource }) {
  return <a href={source.url} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">
    {source.standard} · {source.edition}
  </a>;
}

type BrowseEntry = { id: string; name: string; family: MaterialFamily; profile?: string; source: CatalogSource };
const PAGE_SIZE = 10;
const searchKey = (value: string) => value.toLowerCase().replace(/[\s×]/g, char => char === '×' ? 'x' : '');

export function CatalogBrowser<T extends BrowseEntry>({ entries, renderEntry }: {
  entries: readonly T[];
  renderEntry: (entry: T) => ReactNode;
}) {
  const [family, setFamily] = useState('');
  const [profile, setProfile] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const [selectedId, setSelectedId] = useState('');
  const inFamily = useMemo(() => entries.filter(entry => !family || entry.family === family), [entries, family]);
  const profiles = useMemo(() => [...new Set(inFamily.flatMap(entry => entry.profile ? [entry.profile] : []))], [inFamily]);
  const matches = useMemo(() => {
    const wanted = query.trim().split(/\s+/).map(searchKey);
    return inFamily.filter(entry => {
      if (profile && entry.profile !== profile) return false;
      const index = searchKey(`${entry.name} ${entry.family} ${entry.profile ?? ''} ${entry.source.standard}`);
      return wanted.every(token => index.includes(token));
    });
  }, [inFamily, profile, query]);
  const currentPage = matches.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE);
  const selected = currentPage.find(entry => entry.id === selectedId) ?? currentPage[0];
  const pageCount = Math.ceil(matches.length / PAGE_SIZE);

  return <div className="space-y-3">
    <div className={profiles.length ? 'grid gap-2 sm:grid-cols-3' : 'grid gap-2 sm:grid-cols-2'}>
      <label className="text-xs font-medium">Material family
        <select className={catalogSelectStyle} value={family} onChange={event => {
          setFamily(event.target.value);
          setProfile('');
          setPage(0);
        }}>
          <option value="">All materials</option>
          {MATERIAL_FAMILIES.filter(value => entries.some(entry => entry.family === value))
            .map(value => <option key={value}>{value}</option>)}
        </select>
      </label>
      {profiles.length > 0 && <label className="text-xs font-medium">Profile
        <select className={catalogSelectStyle} value={profile} onChange={event => { setProfile(event.target.value); setPage(0); }}>
          <option value="">All profiles</option>
          {profiles.map(value => <option key={value}>{value}</option>)}
        </select>
      </label>}
      <label className="text-xs font-medium">Search catalog
        <Input className="mt-1 h-9" type="search" value={query} onChange={event => { setQuery(event.target.value); setPage(0); }} />
      </label>
    </div>
    <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <div className="min-w-0 rounded-md border">
        {currentPage.map(entry => <button
          type="button" key={entry.id} aria-pressed={entry === selected}
          onClick={() => setSelectedId(entry.id)}
          className="block w-full border-b px-2 py-1.5 text-left text-xs leading-5 last:border-b-0 hover:bg-muted aria-pressed:bg-accent/15 focus-visible:outline focus-visible:outline-accent"
        >
          <span className="block break-words font-medium">{entry.name}</span>
          <span className="text-[11px] text-muted-foreground">{entry.profile ?? entry.source.standard}</span>
        </button>)}
        {!currentPage.length && <p className="p-3 text-xs text-muted-foreground" role="status">No matching definitions.</p>}
        {pageCount > 1 && <div className="flex items-center justify-between gap-1 border-t px-2 py-1">
          <Button type="button" size="sm" variant="ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-xs tabular-nums" aria-live="polite">{page + 1} / {pageCount}</span>
          <Button type="button" size="sm" variant="ghost" disabled={page >= pageCount - 1} onClick={() => setPage(page + 1)}>Next</Button>
        </div>}
      </div>
      {selected && <div key={selected.id} className="min-w-0 space-y-2 rounded-md border bg-muted/20 p-3 text-xs">
        <h3 className="text-sm font-semibold">{selected.name}</h3>
        <CatalogSourceLink source={selected.source} />
        {renderEntry(selected)}
      </div>}
    </div>
  </div>;
}
