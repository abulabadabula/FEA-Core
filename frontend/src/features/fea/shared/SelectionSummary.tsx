import { PropertySummary } from './EntityProperties';

export function SelectionSummary({items,onSection,onLoads}: {
  items:{kind:string;section?:string;material?:string}[];
  onSection?:()=>void;onLoads?:()=>void;
}) {
  const kinds=[...new Set(items.map(item=>item.kind))];
  const common=(field:'section'|'material')=>{
    const values=[...new Set(items.map(item=>item[field]))];
    return values.length===1?values[0]??'Unassigned':'Multiple values';
  };
  return <section className="space-y-2 text-xs" aria-label="Selection summary">
    <h3>{items.length} objects selected</h3>
    {kinds.map(kind=><PropertySummary key={kind} label={kind}>{items.filter(item=>item.kind===kind).length}</PropertySummary>)}
    {kinds.length===1&&['frame','area','shell'].includes(kinds[0])&&<>
      <PropertySummary label="Section">{common('section')}</PropertySummary>
      <PropertySummary label="Material">{common('material')}</PropertySummary>
      {onSection&&<button type="button" className="text-accent" onClick={onSection}>Assign section to {items.length} objects</button>}
    </>}
    {kinds.length===1&&['node','frame','area','shell'].includes(kinds[0])&&onLoads&&<button type="button" className="block text-accent" onClick={onLoads}>Assign loads to {items.length} objects</button>}
  </section>;
}
