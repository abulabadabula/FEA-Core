import { useEffect, useState } from 'react';
import { useAppDispatch, useAppSelector } from '@/app/store/hooks';
import { addMaterial } from '@/app/store/slices/propertiesSlice';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import type { Material } from '@/app/store/slices/propertiesSlice';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { MATERIAL_FAMILIES } from '@/core/catalog/catalogTypes';
import { useModelReadOnly } from '@/features/fea/shared/ModelEditScope';
import { MaterialCatalogPanel } from './DefinitionCatalogs';

interface MaterialManagerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialSnapshot?:{name:string;youngsModulus:number;poissonRatio?:number;density?:number};
  initialType?: Material['type'];
}

export function MaterialManagerDialog({
  open,
  onOpenChange,
  initialType,
  initialSnapshot,
}: MaterialManagerDialogProps) {
  const dispatch = useAppDispatch();
  const readOnly = useModelReadOnly();
  const materials = useAppSelector((s) => s.properties.materials);
  const defaultTab = initialType || initialSnapshot ? 'custom' : 'catalog';

  const [matName, setMatName] = useState('');
  const [matType, setMatType] = useState<Material['type']>(initialType ?? 'Concrete');
  const [matE, setMatE] = useState('30000');
  const [matNu, setMatNu] = useState('0.2');
  const [matDensity, setMatDensity] = useState('2400');

  useEffect(() => {
    if (!open) return;
    if(initialSnapshot){setMatName(initialSnapshot.name);setMatType('Custom');setMatE(String(initialSnapshot.youngsModulus));setMatNu(initialSnapshot.poissonRatio===undefined?'':String(initialSnapshot.poissonRatio));setMatDensity(initialSnapshot.density===undefined?'':String(initialSnapshot.density));return;}
    setMatName('');
    setMatType(initialType ?? 'Concrete');
    if (initialType === 'Steel') {
      setMatE('206000');
      setMatNu('0.3');
      setMatDensity('7850');
    } else if (initialType === 'Timber') {
      setMatE('11000');
      setMatNu('0.35');
      setMatDensity('500');
    } else {
      setMatE('30000');
      setMatNu('0.2');
      setMatDensity('2400');
    }
  }, [open, initialType, initialSnapshot]);

  const [error, setError] = useState('');
  const handleAddMaterial = () => {
    if (readOnly) return;
    if (!matName.trim() || !matE.trim() || !matNu.trim() || !matDensity.trim()) {
      setError('Complete all material fields.');
      return;
    }
    const E = Number(matE);
    const nu = Number(matNu);
    const density = Number(matDensity);
    if (!Number.isFinite(E) || E <= 0 || !Number.isFinite(nu) || nu <= -1 || nu >= 0.5 || !Number.isFinite(density) || density <= 0) {
      setError('Enter positive modulus and density and a Poisson ratio between −1 and 0.5.');
      return;
    }

    dispatch(addMaterial({
      name: matName.trim(),
      type: matType,
      youngsModulus: E,
      poissonRatio: nu,
      density,
    }));
    setMatName('');
    setError('');
  };

  return (
    <Dialog open={open && !readOnly} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl max-h-[88vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Define Material Properties</DialogTitle>
          <DialogDescription>Add a catalog material or enter the elastic properties for a custom material.</DialogDescription>
        </DialogHeader>
        <Tabs defaultValue={defaultTab}>
          <TabsList aria-label="Material library views"><TabsTrigger value="catalog">Standards Catalog</TabsTrigger><TabsTrigger value="custom">Custom</TabsTrigger><TabsTrigger value="model">In Model ({materials.length})</TabsTrigger></TabsList>
          <TabsContent value="catalog"><MaterialCatalogPanel /></TabsContent>
          <TabsContent value="custom" className="space-y-4">
          <label className="block space-y-1 text-xs">Copy an existing material
            <select aria-label="Copy material definition" className="w-full rounded border bg-background p-2" value="" onChange={event=>{const material=materials.find(value=>value.id===event.target.value);if(!material)return;setMatName(material.name+' copy');setMatType(material.type);setMatE(String(material.youngsModulus));setMatNu(String(material.poissonRatio));setMatDensity(String(material.density));}}>
              <option value="">Choose a source…</option>{materials.map(material=><option key={material.id} value={material.id}>{material.name}</option>)}
            </select>
          </label>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label className="text-xs">Name</Label>
              <Input className="h-8" value={matName} onChange={(e) => setMatName(e.target.value)} placeholder="e.g., C30 Concrete" />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Type</Label>
              <Select value={matType} onValueChange={(v: Material['type']) => setMatType(v)}>
                <SelectTrigger className="h-8"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {MATERIAL_FAMILIES.map(type => <SelectItem key={type} value={type}>{type}</SelectItem>)}
                  <SelectItem value="Custom">Custom</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Young&apos;s Modulus (E) [MPa]</Label>
              <Input className="h-8" type="number" min="0" value={matE} onChange={(e) => setMatE(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Poisson&apos;s Ratio (ν)</Label>
              <Input className="h-8" type="number" min="-1" max="0.5" step="any" value={matNu} onChange={(e) => setMatNu(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Density (kg/m³)</Label>
              <Input className="h-8" type="number" min="0" value={matDensity} onChange={(e) => setMatDensity(e.target.value)} />
            </div>
          </div>

          <Button onClick={handleAddMaterial} className="w-full h-9">Add Material</Button>
          {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
          </TabsContent>
          <TabsContent value="model">
          <div className="mt-4 border rounded-md">
            <div className="p-2 bg-muted font-medium text-xs">Existing Materials</div>
            <div className="max-h-40 overflow-y-auto">
              {materials.length === 0 && (
                <div className="p-2 text-xs text-muted-foreground text-center">No materials defined yet.</div>
              )}
              {materials.map((m: Material) => (
                <div key={m.id} className="p-2 border-b text-xs flex justify-between items-center last:border-0">
                    <span>{m.name} <span className="text-muted-foreground">({m.type})</span>{m.catalog && <span className="block text-muted-foreground">{m.catalog.standard} · {m.catalog.edition}</span>}</span>
                  <span className="text-muted-foreground">E={m.youngsModulus} MPa</span>
                </div>
              ))}
            </div>
          </div>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
