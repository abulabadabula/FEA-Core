import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useAppSelector } from '@/app/store/hooks';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { TreeViewPanel } from '@/features/tree-view/TreeViewPanel';
import { StoreyPanel } from '@/features/storeys/StoreyPanel';
import { PlanSheetPanel } from '@/features/plan-sheets/PlanSheetPanel';
import { PropertiesLibraryTree } from '@/components/properties/PropertiesLibraryTree';
import { Building2, TreePine, Sliders } from 'lucide-react';
import { PropertyEditorDialog } from '@/features/tree-view/PropertyEditorDialog';
import type { Material, Section } from '@/app/store/slices/propertiesSlice';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';

const normalizeName = (value: string) =>
  value.toLowerCase().replace(/[×x\s_\-]/g, '');

export function InspectorPanel({ showStorey = true, structureContent, propertiesContent, requestedTab, onTabChange, definitionUsage }: { definitionUsage?:(type:'material'|'section',id:string)=>{live:number;snapshots:number}; showStorey?: boolean; structureContent?: ReactNode; propertiesContent?: ReactNode; requestedTab?: 'structure' | 'properties'; onTabChange?: (tab: 'structure' | 'properties') => void } = {}) {
  const mode = useAppSelector((state) => state.ui.modelingMode);
  const readOnly = useModelReadOnly();
  const canShowStorey = showStorey && mode !== '2d' && mode !== '3d';
  const [activeTab, setActiveTab] = useState('storey');
  const shapes = useAppSelector((state) => state.drawing.shapes);
  const [editingProperty, setEditingProperty] = useState<{
    nodeType: 'material' | 'section';
    data: Material | Section;
  } | null>(null);
  const selectedIds = useAppSelector((state) => state.drawing.selectedShapeIds);

  const selectedPropertyRefs = useMemo(() => {
    if (mode === '3d' || mode === '2d') return {};
    const selected = shapes.find(
      (shape) => selectedIds.includes(shape.id) && 'geometry' in shape,
    ) as any;

    if (!selected) {
      return {
        materialId: undefined,
        sectionId: undefined,
        materialName: undefined,
        sectionName: undefined,
      };
    }

    let source = selected;

    if (selected.type === 'node') {
      const connected = shapes.find((shape: any) => {
        if (!('geometry' in shape) || shape.type === 'node') return false;
        const p = shape.properties ?? {};

        return (
          p.nodeId === selected.id ||
          p.startNodeId === selected.id ||
          p.endNodeId === selected.id ||
          p.nodeId === selected.label ||
          p.startNodeId === selected.label ||
          p.endNodeId === selected.label
        );
      });

      if (connected) source = connected;
    }

    const properties = source.properties ?? {};

    return {
      materialId:
        typeof properties.materialId === 'string'
          ? properties.materialId
          : undefined,
      sectionId:
        typeof properties.sectionId === 'string'
          ? properties.sectionId
          : undefined,
      materialName:
        typeof properties.material === 'string'
          ? properties.material
          : undefined,
      sectionName:
        typeof properties.section === 'string'
          ? properties.section
          : undefined,
    };
  }, [shapes, selectedIds, mode]);

  const materialId = useAppSelector((state) => {
    const ref = selectedPropertyRefs;

    // For sectioned members, the section owns the material relationship.
    if (ref.sectionId) {
      const linkedSection = state.properties.sections.find(
        (section) => section.id === ref.sectionId,
      );

      if (
        linkedSection &&
        state.properties.materials.some(
          (item) => item.id === linkedSection.materialId,
        )
      ) {
        return linkedSection.materialId;
      }
    }

    if (ref.materialId && state.properties.materials.some((item) => item.id === ref.materialId)) {
      return ref.materialId;
    }

    if (!ref.materialName) return undefined;

    const exact = state.properties.materials.find(
      (material) =>
        material.name.toLowerCase() === ref.materialName!.toLowerCase(),
    );

    if (exact) return exact.id;

    return state.properties.materials.find(
      (material) =>
        material.type.toLowerCase() === ref.materialName!.toLowerCase(),
    )?.id;
  });

  const sectionId = useAppSelector((state) => {
    const ref = selectedPropertyRefs;

    if (ref.sectionId && state.properties.sections.some((item) => item.id === ref.sectionId)) {
      return ref.sectionId;
    }

    if (!ref.sectionName) return undefined;

    const normalized = normalizeName(ref.sectionName);

    const exact = state.properties.sections.find(
      (section) => normalizeName(section.name) === normalized,
    );

    if (exact) return exact.id;

    return state.properties.sections.find((section) => {
      const candidate = normalizeName(section.name);
      return candidate.startsWith(normalized) || normalized.startsWith(candidate);
    })?.id;
  });

  return (
    <div className="h-full flex flex-col bg-editor-panel border-l border-border">
      <Tabs value={requestedTab ?? (!canShowStorey && activeTab === 'storey' ? 'structure' : activeTab)} onValueChange={tab => { setActiveTab(tab); if (tab === 'structure' || tab === 'properties') onTabChange?.(tab); }} className="flex flex-col h-full">
        <TabsList className="w-full justify-start rounded-none border-b border-border bg-transparent h-10 px-2 gap-1">
          {canShowStorey && <TabsTrigger value="storey" className="text-xs gap-1.5 data-[state=active]:bg-editor-active data-[state=active]:text-accent">
            <Building2 className="w-3.5 h-3.5" /> Storey
          </TabsTrigger>}
          <TabsTrigger value="structure" className="text-xs gap-1.5 data-[state=active]:bg-editor-active data-[state=active]:text-accent">
            <TreePine className="w-3.5 h-3.5" /> Structure
          </TabsTrigger>
          <TabsTrigger value="properties" className="text-xs gap-1.5 data-[state=active]:bg-editor-active data-[state=active]:text-accent">
            <Sliders className="w-3.5 h-3.5" /> {mode === '2d' || mode === '3d' ? 'Materials & sections' : 'Properties'}
          </TabsTrigger>
        </TabsList>

        {canShowStorey && <TabsContent value="storey" className="flex-1 min-h-0 overflow-y-auto mt-0 p-2 space-y-2">
          <PlanSheetPanel />
          <StoreyPanel />
        </TabsContent>}

        <TabsContent value="structure" className="flex-1 min-h-0 overflow-y-auto mt-0 p-2">
          {structureContent ?? <TreeViewPanel />}
        </TabsContent>

        <TabsContent value="properties" className="flex-1 min-h-0 overflow-y-auto mt-0 p-2">
          <fieldset disabled={readOnly}>{propertiesContent}</fieldset>
          <PropertiesLibraryTree
            selectedMaterialId={materialId}
            selectedSectionId={sectionId}
            onEditMaterial={(material) =>
              !readOnly && setEditingProperty({
                nodeType: 'material',
                data: material,
              })
            }
            onEditSection={(section) =>
              !readOnly && setEditingProperty({
                nodeType: 'section',
                data: section,
              })
            }
          />
        </TabsContent>

      </Tabs>

      <PropertyEditorDialog
        usage={editingProperty?definitionUsage?.(editingProperty.nodeType,editingProperty.data.id):undefined}
        nodeType={editingProperty?.nodeType ?? 'material'}
        data={editingProperty?.data ?? null}
        open={editingProperty !== null && !readOnly}
        onOpenChange={(open) => {
          if (!open) setEditingProperty(null);
        }}
      />
    </div>
  );
}
