import { useState, type FormEvent } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { Alert, Button, Card, Empty, Field, inputClass } from "../components/ui";

interface Member { id: number; email: string; full_name: string; role: string; joined_at: string }
interface Invite { id: number; email: string; role: string; created_at: string; accepted_at: string | null }
interface AuditRow { id: number; action: string; entity: string; entity_id: number | null; actor: string | null; created_at: string; detail: Record<string, unknown> }
interface Summary { members: number; active_users: number; adoption_rate: number; by_event: { event: string; count: number; users: number }[] }

export default function Team() {
  const { me, can } = useAuth();
  const members = useApi<Member[]>("/api/team/members");
  const invites = useApi<Invite[]>(can("admin") ? "/api/team/invitations" : null);
  const audit = useApi<AuditRow[]>(can("admin") ? "/api/team/audit?limit=50" : null);
  const summary = useApi<Summary>(can("admin") ? "/api/analytics/summary?days=30" : null);
  const [invite, setInvite] = useState({ email: "", role: "viewer" });
  const [link, setLink] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function sendInvite(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const res = await post<{ accept_path: string }>("/api/team/invitations", invite);
      setLink(`${window.location.origin}${res.accept_path}`);
      setInvite({ email: "", role: "viewer" });
      invites.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function changeRole(id: number, role: string) {
    setError(null);
    try {
      await api(`/api/team/members/${id}`, { method: "PATCH", body: JSON.stringify({ role }) });
    } catch (err) {
      setError((err as Error).message);
    }
    members.reload();
  }

  async function remove(id: number) {
    if (!window.confirm("Remove this member from the organization?")) return;
    try {
      await api(`/api/team/members/${id}`, { method: "DELETE" });
      members.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title={`Members of ${me?.org_name}`}>
        {error && <div className="mb-3"><Alert>{error}</Alert></div>}
        <ul className="divide-y divide-slate-100">
          {members.data?.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{m.full_name}</p>
                <p className="truncate text-xs text-slate-500">{m.email}</p>
              </div>
              {can("admin") && m.id !== me?.id && m.role !== "owner" ? (
                <>
                  <select aria-label={`Role for ${m.full_name}`} className={`${inputClass} w-32`} value={m.role} onChange={(e) => changeRole(m.id, e.target.value)}>
                    {["admin", "analyst", "viewer"].map((r) => <option key={r}>{r}</option>)}
                  </select>
                  <Button variant="secondary" onClick={() => remove(m.id)}>Remove</Button>
                </>
              ) : <span className="rounded-full bg-slate-100 px-2 py-1 text-xs capitalize">{m.role}</span>}
            </li>
          ))}
        </ul>
      </Card>

      {can("admin") ? (
        <>
          <Card title="Invite a teammate">
            <form onSubmit={sendInvite} className="grid gap-3 sm:grid-cols-[1fr_140px_auto] sm:items-end">
              <Field label="Email"><input required type="email" className={inputClass} value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} /></Field>
              <Field label="Role">
                <select className={inputClass} value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })}>
                  {["viewer", "analyst", ...(me?.role === "owner" ? ["admin"] : [])].map((r) => <option key={r}>{r}</option>)}
                </select>
              </Field>
              <Button type="submit">Invite</Button>
            </form>
            {link && (
              <div className="mt-3"><Alert kind="success">Share this link (valid 7 days): <code className="break-all">{link}</code></Alert></div>
            )}
            <ul className="mt-3 space-y-1 text-sm">
              {invites.data?.map((i) => (
                <li key={i.id} className="flex justify-between text-slate-600">
                  <span>{i.email} · {i.role}</span>
                  <span>{i.accepted_at ? "accepted" : "pending"}</span>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="Product analytics · last 30 days">
            {summary.data ? (
              <>
                <dl className="mb-3 grid grid-cols-3 gap-2 text-center">
                  {[["Members", summary.data.members], ["Active users", summary.data.active_users], ["Adoption", `${Math.round(summary.data.adoption_rate * 100)}%`]].map(([k, v]) => (
                    <div key={k} className="rounded-lg bg-slate-50 p-2"><dt className="text-xs text-slate-500">{k}</dt><dd className="text-lg font-semibold">{v}</dd></div>
                  ))}
                </dl>
                {summary.data.by_event.length ? (
                  <ResponsiveContainer width="100%" height={220}>
                    <BarChart data={summary.data.by_event} layout="vertical" margin={{ left: 40 }}>
                      <XAxis type="number" allowDecimals={false} />
                      <YAxis type="category" dataKey="event" width={130} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="count" fill="#0f766e" />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <Empty>No usage recorded yet.</Empty>}
              </>
            ) : <Empty>Loading…</Empty>}
          </Card>

          <Card title="Audit log">
            <ul className="max-h-80 space-y-1 overflow-auto text-sm">
              {audit.data?.map((a) => (
                <li key={a.id} className="flex justify-between gap-2 border-b border-slate-100 py-1">
                  <span><strong>{a.actor ?? "system"}</strong> {a.action} {a.entity}{a.entity_id ? ` #${a.entity_id}` : ""}</span>
                  <time className="whitespace-nowrap text-xs text-slate-500">{new Date(a.created_at).toLocaleString()}</time>
                </li>
              ))}
            </ul>
          </Card>
        </>
      ) : <Card><Alert kind="info">Only admins can invite members, view the audit log and see usage analytics.</Alert></Card>}
    </div>
  );
}
