import { useEffect, useRef } from 'react';

export function useDrawingKeys(options: {
  tool: 'select' | 'node' | 'frame' | 'area' | 'shell';
  onFinishArea: () => void;
  onCancel: () => void;
}) {
  const current = useRef(options);
  current.current = options;
  useEffect(() => {
    function keyDown(event: KeyboardEvent) {
      const { tool, onFinishArea, onCancel } = current.current;
      const target = event.target as HTMLElement | null;
      if (tool === 'select' || event.repeat || target?.closest('input,textarea,select,button,[contenteditable="true"],[role="menu"],[role="dialog"]')) return;
      if (event.key === 'Escape' || event.key === 'Enter' && (tool === 'area' || tool === 'shell')) {
        // Capture Enter before TreeRow handles it as another selection click.
        event.preventDefault(); event.stopPropagation();
        if (event.key === 'Escape') onCancel(); else onFinishArea();
      }
    }
    window.addEventListener('keydown', keyDown, true);
    return () => window.removeEventListener('keydown', keyDown, true);
  }, []);
}
