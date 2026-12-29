import {useState} from "react";
import {BrainCircuit,ClipboardCheck,History,ScrollText} from "lucide-react";
import {api,date,readable,useQuery} from "./api";
import {Badge,InlineError,Notice,QueryContent} from "./ui";
import type {AuthStatus,Explanation,Finding,Page,ReviewEvent,ReviewStatus} from "./types";

function ExplanationPanel({finding}:{finding:Finding}){
  const access=useQuery<AuthStatus>("/auth/status");
  const [pending,setPending]=useState(false),[explanation,setExplanation]=useState<Explanation|null>(null),[error,setError]=useState<unknown>(null);
  async function explain(mode:"grounded"|"ollama"){
    setPending(true);setError(null);setExplanation(null);
    try{setExplanation(await api<Explanation>("/findings/"+finding.id+"/explanation",{method:"POST",body:JSON.stringify({mode})}));}
    catch(e){setError(e);}finally{setPending(false);}
  }
  return <section className="review-tools-section"><div className="review-section-title"><BrainCircuit size={19}/><h3>Contextual explanation</h3></div><p className="fine-print">Retrieve the finding’s structural context and review guidance. No raw code is sent to a model.</p>
    <div className="tool-actions"><button className="button primary small" onClick={()=>void explain("grounded")} disabled={pending}><BrainCircuit size={16}/>{pending?"Preparing explanation…":"Explain finding"}</button>{access.data?.ollama_enabled&&<button className="button secondary small" disabled={pending} onClick={()=>void explain("ollama")}>Use local LLM</button>}</div>
    <InlineError error={error}/>
    {explanation&&<div className="explanation-result"><div className="explanation-head"><strong>{explanation.summary}</strong><Badge value={readable(explanation.generation_status)} kind={explanation.generation_status==="local_llm_generated"?"completed":"neutral"}/></div><p>{explanation.explanation}</p><h4>Suggested verification test</h4><p>{explanation.suggested_test}</p><div className="source-list"><h4>Retrieved evidence</h4>{explanation.sources.map(source=><div key={source.id} className="source-item"><div><span className="source-id">{source.id}</span><strong>{source.title}</strong>{explanation.citations.includes(source.id)&&<span className="source-cited">Cited</span>}</div>{source.path&&<code>{source.path}{source.start_line!==null?":"+source.start_line+"–"+source.end_line:""}</code>}<p>{source.text}</p>{source.reference&&<code className="source-ref" title={source.reference}>{source.reference}</code>}</div>)}</div><Notice type="warning">{explanation.warnings.join(" ")}</Notice></div>}
  </section>;
}
export function ReviewTools({finding,onUpdated}:{finding:Finding;onUpdated:()=>void}){
  const [status,setStatus]=useState<ReviewStatus>(finding.review_status as ReviewStatus),[note,setNote]=useState(""),[pending,setPending]=useState(false),[error,setError]=useState<unknown>(null),[saved,setSaved]=useState(false);
  const history=useQuery<Page<ReviewEvent>>("/findings/"+finding.id+"/review-history?limit=20");
  async function save(){
    setPending(true);setError(null);setSaved(false);
    try{await api<Finding>("/findings/"+finding.id+"/review",{method:"PATCH",body:JSON.stringify({expected_status:finding.review_status,status,note:note.trim()||null})});setNote("");setSaved(true);onUpdated();history.refresh();}
    catch(e){setError(e);onUpdated();}finally{setPending(false);}
  }
  return <>
    <ExplanationPanel finding={finding}/>
    <section className="review-tools-section"><div className="review-section-title"><ClipboardCheck size={19}/><h3>Manual review decision</h3></div><p className="fine-print">A status is your annotation, not an automatically verified fix. Do not put secrets in notes.</p>
      <div className="review-form"><label htmlFor="finding-review-status">Review status</label><select id="finding-review-status" value={status} onChange={e=>{setStatus(e.target.value as ReviewStatus);setSaved(false);}}><option value="open">Open / reopen</option><option value="accepted">Accepted for follow-up</option><option value="dismissed">Dismissed</option><option value="resolved">Marked resolved manually</option></select><label htmlFor="review-note">Review note</label><textarea id="review-note" rows={3} maxLength={1000} placeholder="Brief decision or reason…" value={note} onChange={e=>{setNote(e.target.value);setSaved(false);}}/><button className="button primary small" disabled={pending||(status===finding.review_status&&!note.trim())||(["dismissed","resolved"].includes(status)&&!note.trim())} onClick={()=>void save()}>{pending?"Saving…":"Save review decision"}</button></div>
      <InlineError error={error}/>{saved&&<Notice type="success">Review decision saved.</Notice>}
      <div className="review-section-title history-title"><History size={17}/><h3>Review history</h3></div>
      <QueryContent query={history}>{data=>data.items.length?<div className="history-list">{data.items.map(event=><div key={event.id} className="history-item"><div><Badge value={event.previous_status} kind="neutral"/><span>→</span><Badge value={event.new_status} kind={event.new_status==="accepted"||event.new_status==="resolved"?"completed":"neutral"}/><time>{date(event.created_at)}</time></div>{event.note&&<p>{event.note}</p>}</div>)}{data.total>data.items.length&&<small className="muted">Showing the latest {data.items.length} events of {data.total}.</small>}</div>:<p className="fine-print">No manual review events yet.</p>}</QueryContent>
    </section>
  </>;
}
