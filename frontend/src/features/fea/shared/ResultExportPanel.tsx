import { useState } from 'react';
import { Button } from '@/components/ui/button';
import type { ResultOverview } from '@/lib/backend/contracts';
import type { ResultData } from './resultData';
import { exportResultData, tableRowCounts } from './localResultExport';
import { resultFieldLabel } from './resultLabels';
import { ServerResultExportPanel } from './ServerResultExportPanel';

export function ResultExportPanel({ overview, data, active = true }: { overview: ResultOverview; data: ResultData; active?: boolean }) {
  return <LocalExport key={overview.result_id} overview={overview} data={data} active={active}/>;
}
function LocalExport({ overview, data, active }: { overview: ResultOverview; data: ResultData; active: boolean }) {
  const counts = tableRowCounts(data.rows), fields = Object.keys(counts), cases = [...new Set(data.rows.map(row => row.case_id))];
  const [selected, setSelected] = useState(fields), [selectedCases, setCases] = useState(cases), [format, setFormat] = useState<'csv' | 'json'>('csv');
  const [error, setError] = useState(''), [message, setMessage] = useState(''), [legacy, setLegacy] = useState(false);
  const rows = data.rows.filter(row => selected.includes(row.field) && selectedCases.includes(row.case_id)).length;
  function download() {
    setError(''); setMessage('');
    try {
      const output = exportResultData(data, overview, selected, selectedCases, format);
      const blob = new Blob([output.content], { type: output.mediaType }), url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = output.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage(`Downloaded ${output.rows} rows from ${selected.length} selected tables. Generated in your browser; no server export task was created.`);
    } catch (error) { setError(error instanceof Error ? error.message : 'Unable to create the file.'); }
  }
  return <section aria-label="Result export" className="space-y-4">
    <div><h4 className="font-semibold">Export selected result tables</h4><p className="mt-1 text-sm text-muted-foreground">Tick the tables and load cases to include in one file. The download uses the results already in memory and works in the free cloud profile.</p></div>
    <fieldset className="space-y-2 rounded border p-3"><legend className="px-1 font-medium">Result tables</legend>
      <div className="flex gap-2"><Button size="sm" variant="outline" onClick={() => { setSelected(fields); setError(''); }}>Select all tables</Button><Button size="sm" variant="outline" onClick={() => setSelected([])}>Clear tables</Button></div>
      <div className="grid gap-2 sm:grid-cols-2">{fields.map(field => <label key={field} className="flex items-center justify-between gap-2 rounded border p-2"><span className="flex items-center gap-2"><input type="checkbox" aria-label={`Export ${resultFieldLabel(field)}`} checked={selected.includes(field)} onChange={e => setSelected(current => e.target.checked ? [...current, field] : current.filter(value => value !== field))}/>{resultFieldLabel(field)}</span><span className="text-xs text-muted-foreground">{counts[field]} rows</span></label>)}</div>
    </fieldset>
    <fieldset className="rounded border p-3"><legend className="px-1 font-medium">Load cases</legend><div className="flex flex-wrap gap-3">{cases.map(id => <label key={id} className="flex items-center gap-2"><input type="checkbox" aria-label={`Export case ${id}`} checked={selectedCases.includes(id)} onChange={e => setCases(current => e.target.checked ? [...current, id] : current.filter(value => value !== id))}/>{id}</label>)}</div></fieldset>
    <label className="block">File format<select aria-label="Export format" className="ml-3 rounded border bg-background p-2" value={format} onChange={e => setFormat(e.target.value as 'csv' | 'json')}><option value="csv">CSV — combined tables for spreadsheets</option><option value="json">JSON — complete selected rows and provenance</option></select></label>
    <p className="text-xs text-muted-foreground">Exports retain source SI units (N, m, Pa), full float64 values, missing-value flags and sampling metadata. CSV identifies each table and component; JSON also includes quality and provenance. Display unit conversions do not alter the exported data.</p>
    <div className="flex flex-wrap items-center gap-3"><Button size="sm" disabled={!rows} onClick={download}>Download selected tables</Button><span className="text-sm">{selected.length} tables · {selectedCases.length} cases · {rows} result rows</span></div>
    {!rows && <p role="status">Select at least one table and load case with data to enable download.</p>}
    {message && <p role="status" className="rounded border p-3">{message}</p>}{error && <p role="alert" className="text-red-700">{error}</p>}
    <details onToggle={e => setLegacy(e.currentTarget.open)} className="rounded border p-3 text-xs text-muted-foreground"><summary className="cursor-pointer">Previously created server export files</summary><p>Cloud server export creation remains disabled by the free-tier policy. Existing completed server exports can still be retrieved here.</p>{legacy && active && <ServerResultExportPanel overview={overview}/>}</details>
  </section>;
}
