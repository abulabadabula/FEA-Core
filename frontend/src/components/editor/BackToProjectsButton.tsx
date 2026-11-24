import { ArrowLeft } from 'lucide-react';
import { useLocation } from 'wouter';
import { useInspectionNavigation } from '@/features/fea/shared/InspectionNavigation';

export function BackToProjectsButton() {
  const [, setLocation] = useLocation();
  const { navigate } = useInspectionNavigation();
  return <button type="button" aria-label="Back to Projects" title="Back to Projects"
    onClick={() => navigate(() => setLocation('/projects'))}
    className="flex shrink-0 items-center gap-1.5 rounded px-2 py-1.5 text-xs font-normal text-muted-foreground hover:bg-editor-hover hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
    <ArrowLeft className="h-4 w-4"/><span>Back to Projects</span>
  </button>;
}
