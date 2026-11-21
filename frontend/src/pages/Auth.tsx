import React, { useState } from "react";
import { useLocation } from "wouter";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/contexts/AuthContext";
import { toast } from "sonner";
import { profile } from '@/lib/backend/config';
import LocalAuth from './LocalAuth';

export default function Auth() {
  return profile === 'local' ? <LocalAuth /> : <CloudAuth />;
}

function CloudAuth() {
  const [, navigate] = useLocation();
  const { signIn } = useAuth();
  
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) { toast.error("Enter your email address."); return; }
    if (password.length < 6) { toast.error("Password must contain at least 6 characters."); return; }

    setLoading(true);
    try {
      const result = await signIn(email, password);
      if (result.error) { toast.error(result.error.message); return; }
      toast.success("Signed in.");
      navigate("/projects");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-background flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        <div className="flex flex-col items-center mb-8">
          <div className="w-12 h-12 bg-primary rounded-lg flex items-center justify-center text-primary-foreground font-bold text-xl mb-4">PDF</div>
          <h1 className="text-2xl font-semibold">Test-PDF Editor</h1>
          <p className="text-sm text-muted-foreground mt-1">Professional PDF annotation and management</p>
        </div>

        <div className="bg-card border border-border rounded-xl shadow-sm p-6">
          <h2 className="mb-2 font-medium">Log In</h2>
          <p className="mb-6 text-sm text-muted-foreground">Invited accounts only. Contact the workspace owner for access.</p>

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <Label htmlFor="fea-login-email">Email</Label>
              <Input id="fea-login-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" className="mt-1.5" autoComplete="email" />
            </div>
            <div>
              <Label htmlFor="fea-login-password">Password</Label>
              <Input id="fea-login-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="At least 6 characters" className="mt-1.5" autoComplete="current-password" />
            </div>
            <Button type="submit" className="w-full" disabled={loading}>
              {loading ? "Processing..." : "Log In"}
            </Button>
          </form>
          
          <div className="mt-4 text-center">
            <button type="button" className="text-sm text-muted-foreground hover:text-primary" onClick={() => navigate("/")}>Back to Home</button>
          </div>
        </div>
      </div>
    </div>
  );
}
