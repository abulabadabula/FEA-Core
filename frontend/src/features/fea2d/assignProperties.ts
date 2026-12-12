import type { Material, Section } from '../../app/store/slices/propertiesSlice';
import type { Area2D, Frame2D } from './model';
import type { AreaSection2D } from './definitions';

export type PropertySource = { id: string; name: string };
export function assignMaterial(target: Frame2D | Area2D, material: Material) {
  target.E = material.youngsModulus * 1000;
  target.massDensity = material.density;
  if ('nu' in target) target.nu = material.poissonRatio;
  target.materialSource = { id: material.id, name: material.name };
}
export function assignFrameSection(target: Frame2D, section: Section, material: Material) {
  target.A = section.area / 1e6;
  target.I = section.Ix / 1e12;
  target.sectionSource = { id: section.id, name: section.name };
  assignMaterial(target, material);
}
export function assignAreaSection(target: Area2D, section: AreaSection2D) {
  Object.assign(target, { E: section.E, nu: section.nu, thickness: section.thickness, behavior: section.behavior });
  target.sectionSource = { id: String(section.id), name: section.name };
  delete target.materialSource;
  if (section.massDensity === undefined) delete target.massDensity;
  else target.massDensity = section.massDensity;
}
