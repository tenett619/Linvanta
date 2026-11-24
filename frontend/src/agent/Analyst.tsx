import {useEffect, useRef, useState, type FormEvent} from 'react';
import {Alert} from '../ui';
import './analyst.css';

import {CoverageNote, Evidence, type Coverage, type Section, type Source} from './Evidence';

type Entity = {kind: string; query: string; status: string; candidates: {value: string; label: string}[]};
type Execution = {tool: string; status: string; arguments?: Record<string, unknown>; duration_ms?: number; detail?: string; coverage?: Coverage};
type Reply = {answer: string; model: string; provider: string; tools_used: string[]; sources: Source[]; warnings: string[]; entities: Entity[]; clarifications: Entity[]; execution: Execution[]; sections?: Section[]};
type Status = {ready: boolean; model: string | null; inference_location?: 'local' | 'tailnet' | 'cloud'; message: string};
type Exchange = {question: string; reply?: Reply};
const questions = [
  'What is the total inventory value in analytics snapshot 1?',
  'What is the actual stock and stock value for SKU LNV-TEST-SKU-PANEL at Finished Goods - LTC?',
  'How is supplier on-time delivery calculated?',
  'Check aluminum inventory in WIP.',
  'Compare our suppliers. Who has the lowest final on-time delivery rate?',
  'Which items have zero actual stock and outstanding purchase orders? Show only those matches.',
  'Compare supplier delivery performance, open purchase orders and inventory positions. Identify the biggest supply chain risks.',
];
const toolLabels: Record<string, string> = {
  resolve_entity: 'Resolve entity', get_open_purchase_orders: 'Open purchase orders',
  get_inventory_balances: 'Inventory balances', get_supply_chain_kpis: 'Supply chain KPIs', get_kpi_definitions: 'KPI definitions',
};

async function request(path: string, init: RequestInit) {
  const response = await fetch('/api/assistant' + path, init);
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'AI Analyst could not complete the request. Please retry.');
  }
  return body;
}

async function streamChat(body: object, signal: AbortSignal, onTool: (event: Execution) => void): Promise<Reply> {
  const response = await fetch('/api/assistant/chat/stream', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body), signal,
  });
  if (!response.ok || !response.body) throw new Error('AI Analyst could not start the request. Please retry.');
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += value;
      let newline;
      while ((newline = buffer.indexOf('\n')) >= 0) {
        const event = JSON.parse(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        if (event.type === 'tool') onTool(event.event);
        if (event.type === 'answer') return event.answer;
        if (event.type === 'error') throw new Error(event.message);
      }
    }
    throw new Error('The analysis ended before an answer arrived. Please retry.');
  } finally {
    await reader.cancel().catch(() => {});
  }
}

export function Analyst() {
  const [status, setStatus] = useState<Status>();
  const [check, setCheck] = useState(0);
  const [question, setQuestion] = useState('');
  const [history, setHistory] = useState<Exchange[]>([]);
  const [pending, setPending] = useState(false);
  const [progress, setProgress] = useState<Execution[]>([]);
  const [error, setError] = useState('');
  const active = useRef<AbortController | undefined>(undefined);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const abort = new AbortController();
    request('/status', {signal: abort.signal}).then(body => {
      if (!abort.signal.aborted) setStatus(body);
    }).catch(failure => {
      if (!abort.signal.aborted) setStatus({ready: false, model: null, message: failure.message});
    });
    return () => abort.abort();
  }, [check]);

  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (history.length) end.current?.scrollIntoView({block: 'nearest'});
  }, [history, pending]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || active.current) return;
    const abort = new AbortController();
    active.current = abort;
    setQuestion('');
    setError('');
    setPending(true);
    setProgress([]);
    const context = history.filter(turn => turn.reply).slice(-2).flatMap(turn => [
      {role: 'user', content: turn.question},
      {role: 'assistant', content: turn.reply!.answer.slice(0, 1000)},
    ]);
    setHistory(current => [...current, {question: text}]);
    try {
      const reply = await streamChat({question: text, history: context}, abort.signal, event => {
        setProgress(current => event.status === 'running' ? [...current, event] : [...current.slice(0, -1), event]);
      });
      if (!abort.signal.aborted) {
        if (typeof reply.answer !== 'string' || !Array.isArray(reply.tools_used) || !Array.isArray(reply.sources)) {
          throw new Error('AI Analyst returned an invalid response. Please retry.');
        }
        setHistory(current => [...current.slice(0, -1), {question: text, reply}]);
      }
    } catch (failure) {
      if (!abort.signal.aborted) {
        setHistory(current => current.slice(0, -1));
        setQuestion(text);
        setError(failure instanceof Error ? failure.message : 'The request failed.');
      }
    } finally {
      if (!abort.signal.aborted) {
        active.current = undefined;
        setPending(false);
      }
    }
  }

  const providerLabel = status?.inference_location === 'tailnet' ? 'Windows Ollama'
    : status?.inference_location === 'cloud' ? 'Cloud inference' : 'Ollama';

  return <div className="analyst">
    <header className="analyst-heading">
      <div><h1>AI Analyst</h1><p className="muted">Ask about ERPNext inventory, supply chain KPIs, or metric definitions.</p></div>
      <span className="badge" role="status">{status?.ready ? `${providerLabel} · ${status.model}` : status ? 'Model unavailable' : 'Checking model…'}</span>
    </header>
    {status && !status.ready && <Alert tone="warning">{status.message}{' '}
      <button onClick={() => {setStatus(undefined); setCheck(n => n + 1);}}>Check again</button>
    </Alert>}
    {!history.length && <section className="panel"><h2>Example questions</h2>
      <div className="analyst-examples">{questions.map(text => <button key={text} onClick={() => {setQuestion(text); input.current?.focus();}}>{text}</button>)}</div>
    </section>}
    {!!history.length && <section className="panel analyst-history" role="log" aria-label="Conversation" aria-live="polite">
      {history.map((turn, index) => <article key={index}>
        <p className="analyst-question"><strong>You</strong>{' '}{turn.question}</p>
        {turn.reply && <div className="analyst-answer">
          <strong>AI Analyst</strong>
          <p>{turn.reply.answer}</p>
          {turn.reply.sections?.map((section, i) => <Evidence key={i} section={section}/>)}
          <div className="analyst-tools" aria-label="Tools used">
            {turn.reply.tools_used.map(tool => <span className="badge" key={tool}>{toolLabels[tool] ?? tool}</span>)}
          </div>
          {turn.reply.entities.length > 0 && <ul aria-label="Identified entities">
            {turn.reply.entities.map((entity, i) => <li key={i}>{entity.query} → {entity.candidates.map(candidate => candidate.value).join(', ')}</li>)}
          </ul>}
          {turn.reply.clarifications.map((entity, i) => <div key={i} className="analyst-tools">
            {entity.candidates.map(candidate => <button key={candidate.value} disabled={pending} onClick={() => {
              setQuestion(turn.question.replace(entity.query, candidate.value) + ` [${entity.kind}: ${candidate.value}]`);
              input.current?.focus();
            }}>{candidate.label} · {candidate.value}</button>)}
          </div>)}
          {turn.reply.warnings.map(warning => <Alert key={warning} tone="warning">{warning}</Alert>)}
          {turn.reply.execution.length > 0 && <details><summary>Tool execution details</summary>
            <ul>{turn.reply.execution.map((step, i) => <li key={i}>
              {toolLabels[step.tool] ?? step.tool} · {step.status} · {step.duration_ms} ms
              {step.arguments && <pre>{JSON.stringify(step.arguments, null, 2)}</pre>}
              {step.detail && <p>{step.detail}</p>}
              {step.coverage && <CoverageNote value={step.coverage}/>}
            </li>)}</ul>
          </details>}
          {turn.reply.sources.length > 0 && <ul className="analyst-sources" aria-label="Data sources">
            {turn.reply.sources.map((source, i) => <li key={i}>
              {source.source === 'erpnext_inventory' ? 'ERPNext inventory' : 'ERPNext analytics'} · Snapshot {source.snapshot_id} · {source.company} · {source.currency}<br/>
              <time dateTime={source.extracted_at}>{source.extracted_at}</time>{source.stale && ' · Stale or historical'}
              {source.filters && <details><summary>Applied filters</summary><pre>{JSON.stringify(source.filters, null, 2)}</pre></details>}
            </li>)}
          </ul>}
        </div>}
      </article>)}
      {pending && <div role="status" className="muted">
        {progress.length ? <><p>Analyzing snapshots…</p><ol>{progress.map((step, i) => <li key={i}>
          {toolLabels[step.tool] ?? step.tool} · {step.status}
        </li>)}</ol></> : <p>Planning the analysis…</p>}
      </div>}
      <div ref={end}/>
    </section>}
    {error && <Alert tone="error">{error}</Alert>}
    <form className="panel analyst-composer" onSubmit={submit}>
      <label htmlFor="analyst-question">Your question</label>
      <textarea id="analyst-question" ref={input} rows={3} value={question} maxLength={1000}
        onChange={event => setQuestion(event.target.value)} disabled={pending} required/>
      <div className="analyst-actions">
        <button type="submit" disabled={!question.trim() || pending || status?.ready === false}>{pending ? 'Working…' : 'Send question'}</button>
        {history.length > 0 && <button type="button" disabled={pending} onClick={() => {setHistory([]); setError(''); input.current?.focus();}}>Clear conversation</button>}
      </div>
    </form>
  </div>;
}
