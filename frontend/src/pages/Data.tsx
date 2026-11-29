import { useState, type FormEvent } from "react";
import { api, ApiError, post, track } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { Alert, Button, Card, Empty, Field, inputClass } from "../components/ui";

interface Dataset { id: number; name: string; source: string; row_count: number; created_at: string; is_public: boolean; uploaded_by: string | null }
interface Check { valid_rows: number; errors: string[] }

const TEMPLATE = "region,year,category,metric,value,unit\nPune,2025,energy,rooftop_solar_mw,412,MW\nPune,2024,energy,rooftop_solar_mw,355,MW\n";

export default function Data() {
  const { can } = useAuth();
  const datasets = useApi<Dataset[]>("/api/datasets");
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [check, setCheck] = useState<Check | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [ok, setOk] = useState<string | null>(null);
  const [apiForm, setApiForm] = useState({ name: "", url: "" });

  const form = () => {
    const fd = new FormData();
    fd.append("file", file!);
    fd.append("name", name);
    return fd;
  };

  async function validate() {
    setErrors([]);
    setOk(null);
    try {
      setCheck(await api<Check>("/api/datasets/validate", { method: "POST", body: form() }));
    } catch (e) {
      setErrors([(e as Error).message]);
    }
  }

  async function upload(e: FormEvent) {
    e.preventDefault();
    setErrors([]);
    try {
      const res = await api<{ rows_imported: number }>("/api/datasets/upload", { method: "POST", body: form() });
      setOk(`Imported ${res.rows_imported} rows. They are visible only to your organization.`);
      setCheck(null);
      setFile(null);
      setName("");
      datasets.reload();
      track("dataset_uploaded", { rows: res.rows_imported });
    } catch (err) {
      const e = err as ApiError;
      setErrors(e.details?.length ? e.details : [e.message]);
    }
  }

  async function importApi(e: FormEvent) {
    e.preventDefault();
    setErrors([]);
    try {
      const res = await post<{ rows_imported: number }>("/api/datasets/import-api", apiForm);
      setOk(`Imported ${res.rows_imported} rows from the API.`);
      datasets.reload();
    } catch (err) {
      const e = err as ApiError;
      setErrors(e.details?.length ? e.details : [e.message]);
    }
  }

  async function remove(id: number) {
    if (!window.confirm("Delete this dataset and all of its rows?")) return;
    await api(`/api/datasets/${id}`, { method: "DELETE" });
    datasets.reload();
  }

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="space-y-4">
        {can("analyst") ? (
          <>
            <Card title="Upload CSV or Excel">
              <form onSubmit={upload} className="space-y-3">
                <Field label="Dataset name"><input required minLength={2} className={inputClass} value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <Field label="File" hint="Columns: region, year, category, metric, value, unit. Category is one of infrastructure, energy, transport, emissions, environment.">
                  <input required type="file" accept=".csv,.xlsx,.xls" className="block w-full text-sm" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setCheck(null); }} />
                </Field>
                <a className="text-sm text-teal-700 underline" href={`data:text/csv;charset=utf-8,${encodeURIComponent(TEMPLATE)}`} download="terragrid-template.csv">
                  Download template
                </a>
                {check && (
                  <Alert kind={check.errors.length ? "error" : "success"}>
                    {check.valid_rows} valid rows.{" "}
                    {check.errors.length ? `${check.errors.length} problem(s) found:` : "Ready to import."}
                    {check.errors.length > 0 && <ul className="mt-1 list-disc pl-5">{check.errors.map((er) => <li key={er}>{er}</li>)}</ul>}
                  </Alert>
                )}
                <div className="flex gap-2">
                  <Button type="button" variant="secondary" disabled={!file} onClick={validate}>Validate</Button>
                  <Button type="submit" disabled={!file || !name}>Import</Button>
                </div>
              </form>
            </Card>
            <Card title="Import from an external API">
              <form onSubmit={importApi} className="space-y-3">
                <Field label="Dataset name"><input required minLength={2} className={inputClass} value={apiForm.name} onChange={(e) => setApiForm({ ...apiForm, name: e.target.value })} /></Field>
                <Field label="HTTPS URL returning a JSON array" hint="Only public https hosts are allowed.">
                  <input required type="url" pattern="https://.*" className={inputClass} value={apiForm.url} onChange={(e) => setApiForm({ ...apiForm, url: e.target.value })} />
                </Field>
                <Button type="submit">Fetch and import</Button>
              </form>
            </Card>
          </>
        ) : <Card><Alert kind="info">Viewers can browse datasets. Ask an admin for the analyst role to import data.</Alert></Card>}
        {ok && <Alert kind="success">{ok}</Alert>}
        {errors.length > 0 && <Alert><ul className="list-disc pl-5">{errors.map((e) => <li key={e}>{e}</li>)}</ul></Alert>}
      </div>

      <Card title="Datasets">
        {datasets.data?.length ? (
          <ul className="divide-y divide-slate-100">
            {datasets.data.map((d) => (
              <li key={d.id} className="flex items-center gap-3 py-2 text-sm">
                <div className="flex-1">
                  <p className="font-medium">{d.name}</p>
                  <p className="text-xs text-slate-500">
                    {d.row_count.toLocaleString()} rows · {d.source} · {d.is_public ? "public baseline" : `private · ${d.uploaded_by ?? ""}`} · {new Date(d.created_at).toLocaleDateString()}
                  </p>
                </div>
                {!d.is_public && can("admin") && <Button variant="secondary" onClick={() => remove(d.id)}>Delete</Button>}
              </li>
            ))}
          </ul>
        ) : <Empty>No datasets.</Empty>}
      </Card>
    </div>
  );
}
