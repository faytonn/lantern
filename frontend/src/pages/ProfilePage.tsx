import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { TopBar } from "@/components/AppShell";
import { Button, Field, Input, LoadingBlock, Section } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { useAuth } from "@/hooks/useAuth";
import { api, errorMessage } from "@/services/api";
import type { User } from "@/types/api";

export default function ProfilePage() {
  const { user } = useAuth();
  return (
    <div className="flex h-full flex-col">
      <TopBar />
      <main className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-3 px-5 py-6">
          <h1 className="text-[26px] leading-tight font-bold tracking-[-0.02em]">Profile</h1>
          {user ? (
            <>
              <ProfileForm user={user} />
              <PasswordForm />
            </>
          ) : (
            <LoadingBlock />
          )}
        </div>
      </main>
    </div>
  );
}

function ProfileForm({ user }: { user: User }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [displayName, setDisplayName] = useState(user.display_name ?? "");
  const [email, setEmail] = useState(user.email);
  useEffect(() => {
    setDisplayName(user.display_name ?? "");
    setEmail(user.email);
  }, [user.display_name, user.email]);
  const save = useMutation({
    mutationFn: () => api.patch<User>("/auth/me", { display_name: displayName.trim(), email: email.trim() }),
    onSuccess: (u) => {
      qc.setQueryData(["me"], u);
      toast({ message: "Profile saved", tone: "ok" });
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  const dirty = displayName.trim() !== (user.display_name ?? "") || email.trim() !== user.email;
  return (
    <Section title="Account">
      <dl className="mb-3 grid grid-cols-3 gap-3 text-[12.5px]">
        <div>
          <dt className="text-[11.5px] text-muted">Username</dt>
          <dd className="font-mono">{user.username}</dd>
        </div>
        <div>
          <dt className="text-[11.5px] text-muted">Role</dt>
          <dd>{user.role}</dd>
        </div>
        <div>
          <dt className="text-[11.5px] text-muted">Member since</dt>
          <dd className="tabular">{new Date(user.created_at).toLocaleDateString()}</dd>
        </div>
      </dl>
      <div className="space-y-3">
        <Field label="Display name">
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={128} />
        </Field>
        <Field label="Email">
          <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Button variant="primary" disabled={!dirty || !email.trim()} loading={save.isPending} onClick={() => save.mutate()}>
          Save profile
        </Button>
      </div>
    </Section>
  );
}

function PasswordForm() {
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const tooShort = next.length > 0 && next.length < 8;
  const mismatch = confirm.length > 0 && confirm !== next;
  const change = useMutation({
    mutationFn: () => api.post("/auth/me/password", { current_password: current, new_password: next }),
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setConfirm("");
      toast({ message: "Password changed", tone: "ok" });
    },
    onError: (e) => toast({ message: errorMessage(e), tone: "error" }),
  });
  return (
    <Section title="Change password">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          change.mutate();
        }}
      >
        <Field label="Current password">
          <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label="New password" hint="At least 8 characters." error={tooShort ? "Password must be at least 8 characters" : null}>
          <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} maxLength={128} />
        </Field>
        <Field label="Confirm new password" error={mismatch ? "Passwords do not match" : null}>
          <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} maxLength={128} />
        </Field>
        <Button type="submit" variant="primary" disabled={!current || next.length < 8 || next !== confirm} loading={change.isPending}>
          Change password
        </Button>
      </form>
    </Section>
  );
}
