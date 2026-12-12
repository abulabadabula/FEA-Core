import { createContext, useContext, useEffect, useLayoutEffect, useState } from 'react';
import type { CircularSectionInput, RectangularSectionInput, SupportReaction } from '@/lib/backend/contracts';
import type { ToolInputs } from './projectChecks';

export interface ToolProps {
  storageKey: string;
  agentReaction?: SupportReaction;
  agentSection?: RectangularSectionInput | CircularSectionInput;
}

export const ToolCheckContext = createContext<{
  initialInputs?: ToolInputs;
  publish: (inputs: ToolInputs | null) => void;
} | null>(null);

export function useToolState<State>(
  storageKey: string, restore: (storageKey: string) => State, persist = true,
) {
  const check = useContext(ToolCheckContext);
  const [state, setState] = useState(() => check?.initialInputs
    ? check.initialInputs as State
    : restore(storageKey));

  useEffect(() => {
    if (check || !persist) return;
    try {
      window.localStorage.setItem(storageKey, JSON.stringify(state));
    } catch {
      // Keep the tool usable when browser storage is unavailable.
    }
  }, [state, storageKey, persist, check]);

  return [state, setState] as const;
}

export function useToolCheckInputs(inputs: object, ready: boolean) {
  const publish = useContext(ToolCheckContext)?.publish;
  useLayoutEffect(() => {
    publish?.(ready ? inputs as ToolInputs : null);
  }, [inputs, publish, ready]);
}
