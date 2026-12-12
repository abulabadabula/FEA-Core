import hollow from './data/atm-2013.json';
import { findSteelSection, STEEL_FAMILIES, steelNames } from '@/features/toolbox/tools/beam-fea/steelSections';
import { steelSection, type SteelRow } from './sectionCatalog';

const atm = {
  standard: 'AS/NZS 1163', edition: 'Austube Mills DCTHS, August 2013',
  url: 'https://www.austubemills.com.au/wp-content/uploads/sites/9/2022/02/atm_dct_sshs_aug13_new-1.pdf#page=28',
};
const open = {
  standard: 'AS/NZS 3679.1', edition: 'Beam FEA NZ table, v6',
  url: 'https://www.steel.org.au/getattachment/0aa90961-ead4-449d-a7a5-4831b5d6e747/Range-and-properties-of-open-sections-_bk122.pdf',
};

export const sections = [
  ...STEEL_FAMILIES.flatMap(profile => steelNames(profile).map(name => {
    const { d, b, tw, tf, A, Ix, Iy, Iu, Iv } = findSteelSection(profile, name)!;
    if (profile === 'EA') {
      return steelSection('ANZ', profile, name, open, { legA: d, legB: b, thickness: tf },
        { area: A, Ix: Iu, Iy: Iv }, undefined, 'L-Section', true);
    }
    return steelSection('ANZ', profile, name, open, { depth: d, flangeWidth: b, webThickness: tw, flangeThickness: tf },
      { area: A, Ix, Iy }, undefined, profile === 'PFC' ? 'PFC' : 'H-Section');
  })),
  ...(hollow as SteelRow[]).map(([profile, name, area, Ix, Iy, J, [a, b, c]]) => {
    const properties = { area, Ix: Ix * 1e6, Iy: Iy * 1e6 };
    const torsion = J * 1e6;
    if (profile === 'CHS') {
      return steelSection('ANZ', profile, name, atm, { outerDiameter: a, thickness: b }, properties, torsion, 'Circular Tube');
    }
    if (profile === 'SHS') {
      return steelSection('ANZ', profile, name, atm, { outsideWidth: a, thickness: c }, properties, torsion, 'Square Tube');
    }
    return steelSection('ANZ', profile, name, atm, { depth: a, width: b, thickness: c }, properties, torsion);
  }),
];
