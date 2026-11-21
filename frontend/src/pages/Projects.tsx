import React, { useEffect, useState } from "react";
import { useLocation } from "wouter";
import { FileText, FolderOpen, Plus, Trash2, LogOut, Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";
import type { UIProject } from '@/lib/backend/projects';

export type Project = UIProject;

export default function Projects() {
  const [, navigate] = useLocation();
  const { user, signOut, projects: projectProvider } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [newProjectName, setNewProjectName] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!user) { navigate("/login"); return; }
    const controller = new AbortController();
    setLoading(true);
    void projectProvider.list(user.id, controller.signal).then(data => {
      if (!controller.signal.aborted) setProjects(data);
    }).catch(error => {
      if (!controller.signal.aborted) toast.error(error instanceof Error ? error.message : 'Failed to load projects');
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [user?.id, navigate, projectProvider]);

  async function handleCreate() {
    const name = newProjectName.trim();
    if (!name) { toast.error("Enter a project name."); return; }
    if (!user) return;

    setCreating(true);
    try {
      const data = await projectProvider.create(name, user.id);
      setNewProjectName("");
      toast.success("Project created.");
      setProjects(previous => [data, ...previous]);
    } catch (error) { toast.error(error instanceof Error ? error.message : 'Failed to create project'); }
    finally { setCreating(false); }
  }

  async function handleDelete(project: Project) {
    const confirmed = window.confirm(`Delete project "${project.name}"?`);
    if (!confirmed) return;

    try {
      await projectProvider.remove(project.id);
      toast.success("Project deleted.");
      setProjects(previous => previous.filter((p) => p.id !== project.id));
    } catch (error) { toast.error(error instanceof Error ? error.message : 'Failed to delete project'); }
  }

  async function handleRename(project: Project) {
    const name = window.prompt("Enter a new project name", project.name);
    if (name === null || !name.trim()) return;

    try {
      await projectProvider.rename(project.id, name.trim());
      toast.success("Project renamed.");
      setProjects(previous => previous.map((p) => (p.id === project.id ? { ...p, name: name.trim() } : p)));
    } catch (error) { toast.error(error instanceof Error ? error.message : 'Failed to rename project'); }
  }

  async function handleLogout() {
    const result = await signOut();
    if (result.error) { toast.error(result.error.message); return; }
    navigate("/login");
  }

  return (
    <div className="min-h-screen bg-background">
      <header className="h-16 border-b border-border bg-card flex items-center justify-between px-6">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 bg-primary rounded flex items-center justify-center text-primary-foreground font-bold">PDF</div>
          <div>
            <div className="font-semibold text-sm">Test-PDF Editor</div>
            <div className="text-xs text-muted-foreground">Project Management</div>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted-foreground hidden sm:inline">{user?.email}</span>
          <Button variant="outline" size="sm" onClick={handleLogout} className="gap-2">
            <LogOut className="w-4 h-4" />Sign out
          </Button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8">
        <div className="flex items-end justify-between mb-8">
          <div>
            <h1 className="text-2xl font-semibold">My Projects</h1>
            <p className="text-sm text-muted-foreground mt-1">Manage your PDF drawings and annotation projects</p>
          </div>
        </div>

        <div className="bg-card border border-border rounded-xl p-5 mb-8">
          <div className="flex items-center gap-2 mb-3">
            <Plus className="w-4 h-4 text-primary" />
            <h2 className="font-medium">New Project</h2>
          </div>
          <div className="flex gap-3">
            <Input
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="e.g. Auckland Warehouse - PDF Markup"
              onKeyDown={(e) => { if (e.key === "Enter") handleCreate(); }}
            />
            <Button onClick={handleCreate} disabled={creating}>
              {creating ? "Creating..." : "Create Project"}
            </Button>
          </div>
        </div>

        <div className="flex items-center justify-between mb-3">
          <h2 className="font-medium">Projects</h2>
          <span className="text-xs text-muted-foreground">{projects.length} projects</span>
        </div>

        {loading ? (
          <div className="text-sm text-muted-foreground py-12 text-center">Loading projects...</div>
        ) : projects.length === 0 ? (
          <div className="border border-dashed border-border rounded-xl py-20 text-center">
            <FolderOpen className="w-10 h-10 mx-auto text-muted-foreground mb-3" />
            <p className="font-medium">No projects yet</p>
            <p className="text-sm text-muted-foreground mt-1">Create a project to get started with PDF Editor</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {projects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                onOpen={() => navigate(`/editor/${project.id}`)}
                onDelete={() => handleDelete(project)}
                onRename={() => handleRename(project)}
              />
            ))}
          </div>
        )}
      </main>
    </div>
  );
}

function ProjectCard({ project, onOpen, onDelete, onRename }: { project: Project; onOpen: () => void; onDelete: () => void; onRename: () => void }) {
  return (
    <div className="bg-card border border-border rounded-xl p-5 hover:border-primary/40 hover:shadow-sm transition-all">
      <div className="flex items-start justify-between">
        <div className="w-10 h-10 rounded-lg bg-primary/10 flex items-center justify-center">
          <FileText className="w-5 h-5 text-primary" />
        </div>
        <div className="flex gap-1">
          <button onClick={onRename} className="w-8 h-8 rounded hover:bg-muted flex items-center justify-center" title="Rename">
            <Pencil className="w-4 h-4 text-muted-foreground" />
          </button>
          <button onClick={onDelete} className="w-8 h-8 rounded hover:bg-destructive/10 flex items-center justify-center" title="Delete">
            <Trash2 className="w-4 h-4 text-destructive" />
          </button>
        </div>
      </div>
      <h3 className="font-medium mt-4 truncate">{project.name}</h3>
      <p className="text-xs text-muted-foreground mt-3">Created on {new Intl.DateTimeFormat("en-NZ", { year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(project.created_at))}</p>
      <Button className="w-full mt-5 gap-2" size="sm" onClick={onOpen}>
        <FolderOpen className="w-4 h-4" />Open Project
      </Button>
    </div>
  );
}
