import { useEffect, useState } from 'react';
import type { SupportReaction } from '@/lib/backend/contracts';

export interface ToolProps {
  storageKey: string;
  agentReaction?: SupportReaction;
}

export function useToolState<State>(
  storageKey: string, restore: (storageKey: string) => State, persist = true,
) {
  const [state, setState] = useState(() => restore(storageKey));

  useEffect(() => {
    if (!persist) return;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(state));
    } catch {
      // Keep the tool usable when browser storage is unavailable.
    }
  }, [state, storageKey, persist]);

  return [state, setState] as const;
}
