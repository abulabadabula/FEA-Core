import { useEffect, useState } from 'react';

export interface ToolProps {
  storageKey: string;
}

export function useToolState<State>(storageKey: string, restore: (storageKey: string) => State) {
  const [state, setState] = useState(() => restore(storageKey));

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(state));
    } catch {
      // Keep the tool usable when browser storage is unavailable.
    }
  }, [state, storageKey]);

  return [state, setState] as const;
}
