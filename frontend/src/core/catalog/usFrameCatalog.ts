import rows from './data/aisc-v16.json';
import { nominalFrames, steelSection, type SteelRow } from './sectionCatalog';

const source = {
  standard: 'AISC Shapes Database',
  edition: 'v16.0',
  url: 'https://www.aisc.org/aisc/publications/steel-construction-manual/shapes-database-v160/',
};
const inch = 25.4;
const openI = new Set(['W', 'HP']);

export const sections = [
  ...(rows as SteelRow[]).map(([profile, name, area, Ix, Iy, J, values]) => {
    const [a, b, c, d] = values.map(value => value * inch);
    const properties = { area: area * inch ** 2, Ix: Ix * inch ** 4, Iy: Iy * inch ** 4 };
    const torsion = J * inch ** 4;
    if (profile === 'L') {
      return steelSection('US', profile, name, source, { legA: a, legB: b, thickness: c }, properties, torsion, undefined, true);
    }
    if (profile === 'HSS-Round' || profile === 'PIPE') {
      return steelSection('US', profile, name, source, { outerDiameter: a, thickness: b }, properties, torsion, 'Circular Tube');
    }
    if (profile === 'HSS-Square') {
      return steelSection('US', profile, name, source, { outsideWidth: a, thickness: c }, properties, torsion, 'Square Tube');
    }
    if (profile === 'HSS-Rectangular') {
      return steelSection('US', profile, name, source, { depth: a, width: b, thickness: c }, properties, torsion);
    }
    return steelSection('US', profile, name, source, { depth: a, flangeWidth: b, webThickness: c, flangeThickness: d },
      properties, torsion, openI.has(profile) ? 'H-Section' : undefined);
  }),
  ...nominalFrames('US'),
];
