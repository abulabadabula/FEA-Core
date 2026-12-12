import { useMemo, useState } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { surfaceSections, type CatalogSurfaceSection } from '@/core/catalog/sectionCatalog';
import { CatalogRegionSelect, CatalogSourceLink, catalogSelectStyle } from './CatalogBrowser';

export function SurfaceCatalogSelect({ onChoose }: { onChoose: (section: CatalogSurfaceSection) => void }) {
  const region = useAppSelector(state => state.ui.catalogRegion);
  const sections = useMemo(() => surfaceSections(region), [region]);
  const [selectedId, setSelectedId] = useState('');
  const selected = sections.find(section => section.id === selectedId);

  return <details className="rounded-md border p-2 text-xs">
    <summary className="cursor-pointer font-medium">Catalog thickness</summary>
    <div className="mt-2 grid gap-2 sm:grid-cols-2">
      <CatalogRegionSelect />
      <label className="text-xs font-medium">Surface preset
        <select className={catalogSelectStyle} value={selected?.id ?? ''} onChange={event => {
          const section = sections.find(entry => entry.id === event.target.value);
          setSelectedId(event.target.value);
          if (section) onChoose(section);
        }}>
          <option value="">Choose thickness</option>
          {sections.map(section => <option key={section.id} value={section.id}>{section.name}</option>)}
        </select>
      </label>
    </div>
    {selected && <p className="mt-2 text-muted-foreground">
      {selected.thicknessMm} mm nominal · <CatalogSourceLink source={selected.source} />
    </p>}
  </details>;
}
