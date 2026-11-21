import { useRef } from 'react';

/** Remember the tool only, never its unfinished node sequence or model edits. */
export function useDrawingCommandMemory<T extends string>({command,onCancel,onRepeat}: {
  command: T | null;
  onCancel: () => void;
  onRepeat: (command: T) => void;
}) {
  const previous=useRef<T|null>(null);
  if(command!==null)previous.current=command;
  return () => {
    if(command!==null)onCancel();
    else if(previous.current!==null)onRepeat(previous.current);
  };
}
