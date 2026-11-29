import { label, type Metric, type Region } from "../lib/api";
import { inputClass } from "./ui";

export function MetricSelect({ metrics, value, onChange, id = "metric" }: {
  metrics: Metric[]; value: string; onChange: (m: string) => void; id?: string;
}) {
  const groups = [...new Set(metrics.map((m) => m.category))];
  return (
    <select id={id} className={inputClass} value={value} onChange={(e) => onChange(e.target.value)}>
      {groups.map((g) => (
        <optgroup key={g} label={g[0].toUpperCase() + g.slice(1)}>
          {metrics.filter((m) => m.category === g).map((m) => (
            <option key={m.metric} value={m.metric}>{label(m.metric)} ({m.unit})</option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}

export function RegionPicker({ regions, selected, onChange, max = 5 }: {
  regions: Region[]; selected: number[]; onChange: (ids: number[]) => void; max?: number;
}) {
  const toggle = (id: number) =>
    onChange(selected.includes(id) ? selected.filter((x) => x !== id) : selected.length < max ? [...selected, id] : selected);
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-slate-700">Regions (up to {max})</legend>
      <div className="flex flex-wrap gap-2">
        {regions.map((r) => {
          const on = selected.includes(r.id);
          return (
            <button
              key={r.id}
              type="button"
              aria-pressed={on}
              onClick={() => toggle(r.id)}
              className={`min-h-9 rounded-full border px-3 text-sm ${
                on ? "border-teal-700 bg-teal-700 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {r.name}
            </button>
          );
        })}
      </div>
    </fieldset>
  );
}
