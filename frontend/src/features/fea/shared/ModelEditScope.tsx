import { createContext, useContext, type ReactNode } from 'react';
const ReadOnlyModel = createContext(false);
export const useModelReadOnly = () => useContext(ReadOnlyModel);
export function ModelEditScope({ readOnly, children }: { readOnly: boolean; children: ReactNode }) {
  return <ReadOnlyModel.Provider value={readOnly}>{children}</ReadOnlyModel.Provider>;
}
