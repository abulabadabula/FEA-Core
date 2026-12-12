import type { CatalogReference, CatalogReferenceRegion, CatalogRegion, CatalogSource, MaterialFamily } from './catalogTypes.ts';

export interface CatalogMaterial {
  id: string;
  region: CatalogReferenceRegion;
  name: string;
  type: MaterialFamily;
  source: CatalogSource;
  youngsModulus: number;
  poissonRatio: number;
  density: number;
  compressiveStrength?: number;
  note: string;
}

const PSI_TO_MPA = 0.006894757293168;
const concreteNote = 'Normal-weight concrete, initial gross elastic stiffness at 28 days. Density and Poisson ratio are modeling defaults.';
const steelNote = 'Linear elastic steel. Verify availability, product form, grade and thickness with the supplier and material certificate.';
const timberNote = 'E is parallel to grain. Density and Poisson ratio are representative inputs. The solver uses isotropic elasticity.';
const aluminumNote = 'Typical elastic constants. Check the alloy, temper and product form from the supplier.';
const glassNote = 'Soda-lime float glass elastic constants. Heat treatment changes strength. Laminate response requires separate modeling.';

const aci = { standard: 'ACI 318', edition: '318-19(22)', url: 'https://www.concrete.org/store/productdetail.aspx?ItemID=318U19' };
const asConcrete = { standard: 'AS 3600', edition: '2018, Table 3.1.2', url: 'https://docs.bentley.com/LiveContent/web/RAM%20Concept%20Help-v16/en/GUID-A756A8CB-A39A-4BF3-87C6-B1A7B813C51B.html' };
const nzConcrete = { standard: 'NZS 3101', edition: '2006, §5.2.3', url: 'https://www.nzta.govt.nz/assets/resources/research/reports/525/docs/525.pdf#page=162' };
const nds = { standard: 'AWC NDS Supplement', edition: '2024', url: 'https://awc.org/wp-content/uploads/2023/11/AWC_DVJR2024_20231130_AWCWebsite.pdf' };
const nzTimber = { standard: 'NZS AS 1720.1', edition: '2022', url: 'https://www.verifiedtimber.co.nz/grading-timber' };
const auTimber = { standard: 'AS 1720.1', edition: '2010', url: 'https://www.timberlinkaustralia.com.au/product-information/technical-information/technical-notes/' };
const usSteel = 'https://www.aisc.org/steel-availability/';
const auSteel = 'https://www.steel.org.au/getattachment/0aa90961-ead4-449d-a7a5-4831b5d6e747/Range-and-properties-of-open-sections-_bk122.pdf';
const atmSteel = 'https://www.austubemills.com.au/resources/';
const glass = 'https://www.pilkington.com/-/media/pilkingtonredesign/downloads/usa/architectural/technical-bulletins/ats-129---properties-of-soda-lime-silica-float-glass.pdf';
const aluminum = 'https://asm.matweb.com/search/SpecificMaterial.asp?bassnum=MA6061T6';
const aluminum6063 = 'https://www.dalsteel.com.au/technical-information/datasheets/Aluminium-Alloy-6063-T6-Extrusions_158.asmx';

function material(
  region: CatalogReferenceRegion, slug: string, name: string, type: MaterialFamily,
  source: CatalogSource, youngsModulus: number, poissonRatio: number, density: number, note: string,
): CatalogMaterial {
  return { id: `${region.toLowerCase()}:material:${slug}`, region, name, type, source, youngsModulus, poissonRatio, density, note };
}

function concrete(region: CatalogRegion, slug: string, name: string, source: CatalogSource, strength: number, modulus: number, density: number) {
  return { ...material(region, slug, name, 'Concrete', source, Math.round(modulus), 0.2, density, concreteNote), compressiveStrength: strength };
}

function steel(region: 'US' | 'ANZ', grade: string, standard: string, edition: string, url: string) {
  return material(region, grade, `${standard} ${grade}`, 'Steel', { standard, edition, url },
    region === 'US' ? 29000e3 * PSI_TO_MPA : 200000, 0.3, 7850, steelNote);
}

function aluminumMaterials(region: 'US' | 'ANZ'): CatalogMaterial[] {
  const extrusion = region === 'US' ? 'ASTM B221 / B221M' : 'AS/NZS 1866';
  return [
    material(region, '6061-t6', '6061-T6 extrusion', 'Aluminum',
      { standard: extrusion, edition: '6061-T6, typical', url: aluminum }, 68900, 0.33, 2700, aluminumNote),
    material(region, '6063-t6', '6063-T6 extrusion', 'Aluminum',
      { standard: extrusion, edition: '6063-T6, typical', url: aluminum6063 }, 69500, 0.33, 2700, aluminumNote),
  ];
}

function glassMaterials(region: CatalogRegion): CatalogMaterial[] {
  const glazing = { US: 'ASTM C1036', AU: 'AS 1288', NZ: 'NZS 4223' }[region];
  const heatTreated = region === 'US' ? 'ASTM C1048' : 'AS/NZS 2208';
  const prefix = region === 'US' ? '' : `${region} `;
  return [
    material(region, 'annealed-float', `${prefix}Annealed float glass`, 'Glass',
      { standard: glazing, edition: 'Pilkington ATS-129', url: glass }, 72000, 0.22, 2500, glassNote),
    material(region, 'tempered-float', `${prefix}Fully tempered float glass`, 'Glass',
      { standard: `${glazing} / ${heatTreated}`, edition: 'Pilkington ATS-129', url: glass }, 72000, 0.22, 2500, glassNote),
  ];
}

const sharedAnzMaterials = [
  steel('ANZ', 'Grade 300', 'AS/NZS 3679.1', '2016', auSteel),
  steel('ANZ', 'C250L0', 'AS/NZS 1163', '2016', atmSteel),
  steel('ANZ', 'C350L0', 'AS/NZS 1163', '2016', atmSteel),
  steel('ANZ', 'C450L0', 'AS/NZS 1163', '2016', atmSteel),
  ...aluminumMaterials('ANZ'),
  material('ANZ', '6060-t5', '6060-T5 extrusion', 'Aluminum',
    { standard: 'AS/NZS 1866', edition: '6060-T5, typical', url: 'https://www.capral.com.au/extrusion-plate-sheet/extrusion/angles-geometrics/flat-bar/' },
    69000, 0.33, 2700, aluminumNote),
];

export function matchesCatalogMaterial(reference: CatalogReference | undefined, entry: CatalogMaterial): boolean {
  if (!reference) return false;
  if (reference.id === entry.id) return true;
  // The old regional catalog used this prefix for all Australian and NZ grades.
  return reference.region === 'ANZ' && (entry.region === 'AU' || entry.region === 'NZ') &&
    reference.standard === entry.source.standard &&
    reference.id === `anz${entry.id.slice(entry.id.indexOf(':'))}`;
}

export const MATERIAL_CATALOG: Record<CatalogRegion, readonly CatalogMaterial[]> = {
  US: [
    ...[3000, 4000, 5000, 6000, 8000].map(psi =>
      concrete('US', `aci-${psi}`, `Normal-weight concrete ${psi / 1000} ksi`, aci, psi * PSI_TO_MPA,
        57000 * Math.sqrt(psi) * PSI_TO_MPA, 2400)),
    steel('US', 'A36', 'ASTM', 'A36/A36M', usSteel),
    steel('US', 'A992', 'ASTM', 'A992/A992M', usSteel),
    steel('US', 'A572 Grade 50', 'ASTM', 'A572/A572M', usSteel),
    steel('US', 'A500 Grade C', 'ASTM', 'A500/A500M', usSteel),
    steel('US', 'A53 Grade B', 'ASTM', 'A53/A53M', usSteel),
    material('US', 'df-l-no2', 'Douglas Fir–Larch No. 2', 'Timber', nds, 1600000 * PSI_TO_MPA, 0.3, 530, timberNote),
    material('US', 'spf-no2', 'Spruce–Pine–Fir No. 2', 'Timber', nds, 1400000 * PSI_TO_MPA, 0.3, 440, timberNote),
    ...aluminumMaterials('US'),
    ...glassMaterials('US'),
    material('US', '6061-t6511', '6061-T6511 extrusion', 'Aluminum',
      { standard: 'ASTM B221', edition: '6061-T6511, typical', url: aluminum }, 68900, 0.33, 2700, aluminumNote),
  ],
  AU: [
    ...[[20, 24000], [25, 26700], [32, 30100], [40, 32800], [50, 34800]].map(([strength, E]) =>
      concrete('AU', `as-n${strength}`, `AU N${strength} concrete`, asConcrete, strength, E, 2400)),
    ...sharedAnzMaterials,
    material('AU', 'au-mgp10', 'AU MGP10 pine', 'Timber', auTimber, 10000, 0.3, 545, timberNote),
    material('AU', 'au-mgp12', 'AU MGP12 pine', 'Timber', auTimber, 12700, 0.3, 545, timberNote),
    ...glassMaterials('AU'),
  ],
  NZ: [
    ...[20, 25, 30, 35, 40, 50].map(strength =>
      concrete('NZ', `nz-${strength}`, `NZ ${strength} MPa concrete`, nzConcrete, strength, 3320 * Math.sqrt(strength) + 6900, 2300)),
    ...sharedAnzMaterials,
    material('NZ', 'nz-sg8', 'NZ SG8 radiata pine', 'Timber', nzTimber, 8000, 0.3, 490, timberNote),
    material('NZ', 'nz-sg10', 'NZ SG10 radiata pine', 'Timber', nzTimber, 10000, 0.3, 490, timberNote),
    ...glassMaterials('NZ'),
  ],
};
