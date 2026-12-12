import { useCallback, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Box, FilePlus, Upload } from 'lucide-react';
import { cn } from '@/lib/utils';
import type { PdfDropZoneProps } from './types';

export function PdfDropZone({
  onFileSelect, onBlankCanvas, on3DCanvas, onResumePdf, className,
}: PdfDropZoneProps & { className?: string }) {
  const [isDragging, setIsDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  }, []);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files[0];
    if (file && file.type === 'application/pdf') {
      onFileSelect(file);
    }
  }, [onFileSelect]);

  const handleFileChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      onFileSelect(file);
    }
  }, [onFileSelect]);

  const moduleButton = 'w-full max-w-md gap-2 hover:border-blue-600 hover:bg-blue-600 hover:text-white focus-visible:bg-blue-600 focus-visible:text-white';

  return (
    <div className={cn('flex h-full w-full flex-col items-center justify-center gap-3 bg-background p-8', className)}>
      <input
        ref={fileInput}
        type="file"
        accept="application/pdf"
        className="hidden"
        onChange={handleFileChange}
      />
      <button
        type="button"
        aria-label="Upload PDF"
        className={cn(
          'flex min-h-36 w-full max-w-md flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed border-border bg-background px-4 py-6 text-center text-sm font-medium transition-colors hover:border-primary focus-visible:outline-2 focus-visible:outline-ring',
          isDragging && 'border-primary bg-primary/5',
        )}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={() => fileInput.current?.click()}
      >
        <Upload className="h-6 w-6 text-muted-foreground" aria-hidden="true" />
        <span>Drop a PDF here or click to upload</span>
      </button>
      {onResumePdf && (
        <Button variant="outline" className="w-full max-w-md" onClick={onResumePdf}>Resume PDF</Button>
      )}
      {onBlankCanvas && (
        <Button variant="outline" className={moduleButton} onClick={onBlankCanvas}>
          <FilePlus className="h-4 w-4" aria-hidden="true" />2D FEA
        </Button>
      )}
      {on3DCanvas && (
        <Button variant="outline" className={moduleButton} onClick={on3DCanvas}>
          <Box className="h-4 w-4" aria-hidden="true" />3D FEA
        </Button>
      )}
    </div>
  );
}
