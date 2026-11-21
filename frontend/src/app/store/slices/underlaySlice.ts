// Sheet underlay state: visibility, alignment and snap settings.
// This is not a building-level list. Heights and elevations belong exclusively
// to storeySlice.

import { createSlice, nanoid, PayloadAction } from '@reduxjs/toolkit';

export interface UnderlayAdjust {
  dxMm: number;
  dyMm: number;
  rotationDeg: number;
}

export interface SheetUnderlay {
  id: string;
  sheetId: string;
  pageIndex?: number;
  name: string;
  overlayVisible: boolean;
  overlayOpacity: number;
  /** Prevent accidental changes after a floor drawing has been aligned. */
  alignmentLocked: boolean;
  tint: string;
  showGhostElements: boolean;
  adjust: UnderlayAdjust;
}

/** Derived geometry view, never stored as an independent floor list. */
export interface StoreyLevel extends SheetUnderlay {
  elevationMm: number;
}

export interface UnderlayState {
  underlays: SheetUnderlay[];
  linkToleranceMm: number;
  pullRadiusMm: number;
  showLinks: boolean;
  ghostSnap: boolean;
  /** Sheet underlay currently being dragged into alignment. */
  alignUnderlayId: string | null;
}

const TINTS = [
  '#ef4444',
  '#2563eb',
  '#16a34a',
  '#f59e0b',
  '#9333ea',
  '#0891b2',
  '#db2777',
  '#65a30d',
];

const ZERO_ADJUST: UnderlayAdjust = {
  dxMm: 0,
  dyMm: 0,
  rotationDeg: 0,
};

function createUnderlay(
  sheetId: string,
  name: string,
  order: number,
  pageIndex?: number,
  overlayVisible = false,
): SheetUnderlay {
  return {
    id: nanoid(),
    sheetId,
    pageIndex,
    name,
    overlayVisible,
    overlayOpacity: 0.4,
    alignmentLocked: false,
    tint: TINTS[order % TINTS.length],
    showGhostElements: true,
    adjust: { ...ZERO_ADJUST },
  };
}

const initialState: UnderlayState = {
  underlays: [],
  linkToleranceMm: 100,
  pullRadiusMm: 500,
  showLinks: true,
  ghostSnap: true,
  alignUnderlayId: null,
};

export const underlaySlice = createSlice({
  name: 'underlay',
  initialState,
  reducers: {
    addUnderlay: (
      state,
      action: PayloadAction<{
        sheetId: string;
        pageIndex?: number;
        name?: string;
        /** Show the new sheet underlay straight away. */
        overlayVisible?: boolean;
        /** Initial translation / rotation of the underlay. */
        adjust?: UnderlayAdjust;
      }>,
    ) => {
      if (state.underlays.some((underlay) => underlay.sheetId === action.payload.sheetId)) {
        return;
      }

      const underlay = createUnderlay(
        action.payload.sheetId,
        action.payload.name ?? action.payload.sheetId,
        state.underlays.length,
        action.payload.pageIndex,
        action.payload.overlayVisible ?? false,
      );

      if (action.payload.adjust) underlay.adjust = { ...action.payload.adjust };

      state.underlays.push(underlay);
    },

    updateUnderlay: (
      state,
      action: PayloadAction<{
        id: string;
        changes: Partial<Omit<SheetUnderlay, 'id' | 'adjust'>>;
      }>,
    ) => {
      const underlay = state.underlays.find((item) => item.id === action.payload.id);
      if (underlay) Object.assign(underlay, action.payload.changes);
    },

    updateUnderlayAdjust: (
      state,
      action: PayloadAction<{
        id: string;
        changes: Partial<UnderlayAdjust>;
      }>,
    ) => {
      const underlay = state.underlays.find((item) => item.id === action.payload.id);
      if (underlay) Object.assign(underlay.adjust, action.payload.changes);
    },

    /** Lock/unlock a floor after manual alignment. A locked floor cannot enter drag alignment. */
    setUnderlayAlignmentLocked: (
      state,
      action: PayloadAction<{ id: string; locked: boolean }>,
    ) => {
      const underlay = state.underlays.find((item) => item.id === action.payload.id);
      if (!underlay) return;

      underlay.alignmentLocked = action.payload.locked;
      if (underlay.alignmentLocked && state.alignUnderlayId === underlay.id) {
        state.alignUnderlayId = null;
      }
    },

    /** Enter / leave interactive drag-to-align mode for a underlay's underlay. */
    setAlignUnderlay: (state, action: PayloadAction<string | null>) => {
      const requested = state.underlays.find((item) => item.id === action.payload);
      if (requested?.alignmentLocked) {
        state.alignUnderlayId = null;
        return;
      }

      state.alignUnderlayId = action.payload;
      if (requested) requested.overlayVisible = true;
    },

    removeUnderlay: (state, action: PayloadAction<string>) => {
      state.underlays = state.underlays.filter((underlay) => underlay.id !== action.payload);
      if (state.alignUnderlayId === action.payload) state.alignUnderlayId = null;
    },

    setLinkToleranceMm: (state, action: PayloadAction<number>) => {
      if (Number.isFinite(action.payload) && action.payload >= 0) {
        state.linkToleranceMm = action.payload;
      }
    },

    setPullRadiusMm: (state, action: PayloadAction<number>) => {
      if (Number.isFinite(action.payload) && action.payload >= 0) {
        state.pullRadiusMm = action.payload;
      }
    },

    setShowLinks: (state, action: PayloadAction<boolean>) => {
      state.showLinks = action.payload;
    },

    setGhostSnap: (state, action: PayloadAction<boolean>) => {
      state.ghostSnap = action.payload;
    },
  },
});

export const {
  addUnderlay,
  updateUnderlay,
  updateUnderlayAdjust,
  setUnderlayAlignmentLocked,
  setAlignUnderlay,
  removeUnderlay,
  setLinkToleranceMm,
  setPullRadiusMm,
  setShowLinks,
  setGhostSnap,
} = underlaySlice.actions;

export { ZERO_ADJUST };

export default underlaySlice;
