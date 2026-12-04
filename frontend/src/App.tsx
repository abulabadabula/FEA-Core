import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Route, Switch, Redirect } from "wouter";
import { AuthProvider, useAuth } from "@/contexts/AuthContext";
import Landing from "@/pages/Landing";
import Auth from "@/pages/Auth";
import Projects from "@/pages/Projects";
import { EditorShell } from "@/components/editor/EditorShell";
import ToolPage from "@/features/toolbox/ToolPage";

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="h-screen flex items-center justify-center text-sm text-muted-foreground">
        Checking your session...
      </div>
    );
  }

  if (!user) {
    return <Redirect to="/login" />;
  }

  return <>{children}</>;
}

function AppRouter() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="h-screen flex items-center justify-center text-sm text-muted-foreground">
        Loading...
      </div>
    );
  }

  return (
    <Switch>
      <Route path="/login">
        {user ? <Redirect to="/projects" /> : <Auth />}
      </Route>
      
      <Route path="/register">
        {user ? <Redirect to="/projects" /> : <Auth />}
      </Route>

      <Route path="/projects">
        <ProtectedRoute>
          <Projects />
        </ProtectedRoute>
      </Route>

      <Route path="/tools/:toolId">
        <ProtectedRoute>
          <ToolPage />
        </ProtectedRoute>
      </Route>

      <Route path="/editor/:projectId">
        <ProtectedRoute>
          <EditorShell />
        </ProtectedRoute>
      </Route>

      <Route path="/">
        <Landing />
      </Route>

      <Route>
        <Redirect to="/" />
      </Route>
    </Switch>
  );
}

function App() {
  return (
    <TooltipProvider>
      <AuthProvider>
        <Toaster position="top-right" />
        <AppRouter />
      </AuthProvider>
    </TooltipProvider>
  );
}

export default App;