import {useState} from "react";
import {Activity,ArrowUpRight,CheckCircle2,ChevronRight,Clock3,Code2,Download,ExternalLink,FileCode2,GitCommit,GitPullRequest,ListFilter,ScanLine,ShieldAlert,XCircle} from "lucide-react";
import {api,ApiError,date,isActive,numeral,pageQuery,pct,readable,safeGithub,shortId,useQuery} from "./api";
import {Badge,Card,Empty,ErrorBox,Header,InlineError,Loading,Notice,Pagination,PanelTitle,Progress,QueryContent,Refresh,ReportButton} from "./ui";
import {ScanTable} from "./Overview";
import {ReviewTools} from "./ReviewTools";
import {isModelAvailabilityError,modelAvailability} from "./modelAvailability";
import type {Features,Finding,Label,Page,Repository,ReviewLabel,Risk,Scan,ScanContext,ScanFile,Severity} from "./types";

export function Scans(){
  const [page,setPage]=useState(0),[repo,setRepo]=useState("");
  const repos=useQuery<Page<Repository>>("/repositories?limit=100");
  const query=useQuery<Page<Scan>>("/scans?"+pageQuery(page,15)+(repo?"&repo_id="+repo:""),5000);
  return <><Header title="Scans" subtitle="Monitor live review jobs and open persisted scan results." actions={<><Refresh onClick={query.refresh}/><a className="button primary" href="#/pull-requests"><ScanLine size={17}/>New scan</a></>}/>
    <Card><div className="filters"><label><span id="scan-repository-label">Repository</span> <select aria-labelledby="scan-repository-label" value={repo} onChange={e=>{setRepo(e.target.value);setPage(0);}}><option value="">All repositories</option>{repos.data?.items.map(r=><option key={r.id} value={r.id}>{r.full_name}</option>)}</select></label><span className="filter-note"><Activity size={15}/>Refreshes every 5 seconds</span></div><QueryContent query={query}>{data=><><ScanTable scans={data.items} repos={repos.data?.items||[]}/><Pagination data={data} page={page} onChange={setPage}/></>}</QueryContent></Card></>;
}

function ScanLife({scan}:{scan:Scan}){
  const milestones=["Queued","Running","Results"];
  const done=scan.status==="completed"||scan.status==="partial";
  const failed=scan.status==="failed"||scan.status==="canceled";
  const index=done?2:scan.status==="queued"?0:scan.status==="running"?1:scan.started_at?1:0;
  return <Card className="lifecycle"><PanelTitle title="Scan lifecycle" detail={scan.stage?"Current stage: "+readable(scan.stage):"Waiting for a worker"} action={<Badge value={scan.status}/>}/><div className="life-progress"><strong>{scan.progress}%</strong><span>{scan.processed_files!==null&&scan.total_files!==null?scan.processed_files+" / "+scan.total_files+" files processed":"File progress unavailable"}</span></div><Progress value={scan.progress} label={false}/><div className="milestones">{milestones.map((name,i)=><div className={"milestone "+(i<index||done?"milestone-done":i===index&&!failed?"milestone-active":i===index&&failed?"milestone-failed":"")} key={name}><div>{i<index||done?<CheckCircle2 size={19}/>:i===index&&failed?<XCircle size={19}/>:i===index?<Activity size={19}/>:<Clock3 size={19}/>}</div><span>{name}</span></div>)}</div><div className="detail-list"><div><span>Started</span><strong>{date(scan.started_at)}</strong></div><div><span>Finished</span><strong>{date(scan.finished_at)}</strong></div><div><span>Last heartbeat</span><strong>{date(scan.heartbeat_at)}</strong></div></div>{scan.status==="partial"&&<Notice type="warning">Partial scan · {scan.skipped_count} skipped file(s). Results cover only the observed code.</Notice>}{scan.error_code&&<Notice type="warning">Reported condition: {readable(scan.error_code)}</Notice>}</Card>;
}
function FilesTable({scanId}:{scanId:string}){
  const [page,setPage]=useState(0);
  const query=useQuery<Page<ScanFile>>("/scans/"+scanId+"/files?"+pageQuery(page,15));
  return <Card><PanelTitle title="Changed files" detail="Observed files and analysis outcomes"/><QueryContent query={query}>{data=>data.items.length?<><div className="table-scroll"><table className="data-table"><thead><tr><th>File</th><th>Language</th><th>Changes</th><th>Analysis</th></tr></thead><tbody>{data.items.map(file=><tr key={file.id}><td><div className="file-name"><FileCode2 size={16}/><span>{file.path}</span></div></td><td className="muted">{file.language||"Unknown"}</td><td className="mono nowrap"><span className="positive">+{file.additions}</span> <span className="negative">−{file.deletions}</span></td><td><Badge value={file.analysis_state} kind={file.analysis_state==="analyzed"?"completed":file.analysis_state==="failed"?"failed":"pending"}/>{file.skip_reason&&<span className="table-secondary">{readable(file.skip_reason)}</span>}</td></tr>)}</tbody></table></div><Pagination data={data} page={page} onChange={setPage}/></>:<Empty icon={FileCode2} title="No persisted files" detail="Files become available after the worker finishes."/ >}</QueryContent></Card>;
}
function FeaturePanel({features}:{features:Features}){
  const [expanded,setExpanded]=useState(false);
  const f=features.features;
  return <Card><PanelTitle title="Scan features" detail={features.schema_version} action={<Badge value={features.eligible_for_training?"Training eligible":"Not eligible"} kind={features.eligible_for_training?"completed":"pending"}/>}/><div className="feature-summary"><div><span>Coverage</span><strong>{pct(f.scan_coverage_ratio)}</strong></div><div><span>Python files analyzed</span><strong>{f.python_files_analyzed??"N/A"}</strong></div><div><span>Added / deleted lines</span><strong>{f.lines_added_listed??"—"} / {f.lines_deleted_listed??"—"}</strong></div></div><button className="button secondary small" aria-expanded={expanded} onClick={()=>setExpanded(!expanded)}>{expanded?"Hide":"Show"} all {Object.keys(f).length} features<ChevronRight size={14}/></button>{expanded&&<dl className="feature-list">{Object.entries(f).map(([name,value])=><div key={name}><dt>{readable(name)}</dt><dd className="mono">{Number.isInteger(value)?value:value.toFixed(4)}</dd></div>)}</dl>}</Card>;
}
function RiskPanel({scanId,eligible}:{scanId:string;eligible:boolean}){
  const query=useQuery<Risk>(eligible?"/scans/"+scanId+"/risk":null);
  return <Card className="risk-card"><PanelTitle title="Review priority" detail="ML advisory signal for additional human review"/>
  {!eligible?<Empty title="Risk score unavailable" detail="A completed scan with eligible Python features is required." icon={Activity}/>:query.loading?<Loading/>:query.error?(isModelAvailabilityError(query.error.code)?<><Notice type={query.error.code==="invalid_model"?"warning":"info"}><strong>{modelAvailability(query.error.code).title}</strong> — {modelAvailability(query.error.code).detail}</Notice><p className="model-status-copy">Your scan is complete. Findings and extracted features are available; a review-priority score requires a configured model.</p><div className="risk-setup-actions"><a className="button primary small" href="#/models">Set up ML model<ArrowUpRight size={15}/></a><button className="button secondary small" onClick={query.refresh}>Retry score</button></div></>:<><Notice type="warning">{query.error.message}</Notice><div className="risk-setup-actions"><a className="link-action" href="#/models">Open ML Lab<ArrowUpRight size={15}/></a><button className="button secondary small" onClick={query.refresh}>Retry score</button></div></>):query.data?<RiskResult risk={query.data}/>:null}</Card>;
}
function RiskResult({risk}:{risk:Risk}){
  const [all,setAll]=useState(false);
  const top=risk.contributions.slice(0,all?risk.contributions.length:6),max=Math.max(0.00001,...top.map(item=>Math.abs(item.logit_contribution)));
  return <>{risk.is_demo&&<Notice type="warning"><strong>Synthetic demo model.</strong> Do not use this score for actual review decisions.</Notice>}
    <div className="risk-value"><div><span>Advisory risk score</span><strong>{risk.risk_score.toFixed(3)}</strong></div><Badge value={risk.classification} kind={risk.classification==="review_advised"?"partial":"completed"}/></div>
    <div className="risk-track"><div style={{width:risk.risk_score*100+"%"}}/><span title={"Threshold "+risk.threshold} style={{left:risk.threshold*100+"%"}}/></div><div className="risk-scale"><span>0</span><span>Threshold {risk.threshold.toFixed(2)}</span><span>1</span></div>
    <div className="subsection"><h3>Feature contributions</h3><p>Signed contributions to the model logit, not causal explanations.</p></div>
    <div className="contributions">{top.map(item=><div className="contribution-row" key={item.feature}><span title={item.feature} className="contribution-name">{readable(item.feature)}</span><div className="contribution-track"><span style={{width:Math.abs(item.logit_contribution)/max*100+"%",background:item.logit_contribution>=0?"var(--amber)":"var(--teal)"}}/></div><strong className="mono">{item.logit_contribution>=0?"+":""}{item.logit_contribution.toFixed(3)}</strong></div>)}</div>
    <button className="button secondary small" onClick={()=>setAll(!all)}>{all?"Show top six":"Show all contributions"}</button><div className="fine-print">Version <span className="mono" title={risk.model_version}>{shortId(risk.model_version)}</span> · not calibrated. {risk.warnings.filter(w=>!w.includes("SYNTHETIC DEMO")).join(" ")}</div></>;
}
function ManualLabel({scanId,eligible}:{scanId:string;eligible:boolean}){
  const query=useQuery<Label>(eligible?"/scans/"+scanId+"/label":null);
  const [label,setLabel]=useState<ReviewLabel|"">(""),[attested,setAttested]=useState(false),[pending,setPending]=useState(false),[error,setError]=useState<unknown>(null),[message,setMessage]=useState("");
  async function save(){if(!label||!attested)return;setPending(true);setError(null);setMessage("");try{await api<Label>("/scans/"+scanId+"/label",{method:"PUT",body:JSON.stringify({label,reviewed_independently:true})});setAttested(false);setMessage("Manual label saved.");query.refresh();}catch(e){setError(e);}finally{setPending(false);}}
  async function remove(){if(!window.confirm("Remove the manual review label for this scan?"))return;setPending(true);setError(null);setMessage("");try{await api<void>("/scans/"+scanId+"/label",{method:"DELETE"});setLabel("");setAttested(false);setMessage("Label removed.");query.refresh();}catch(e){setError(e);}finally{setPending(false);}}
  if(!eligible)return null;
  return <Card><PanelTitle title="Independent review label" detail="Optional human annotation for model training"/>
    {query.loading&&<Loading/>}{query.data?<div className="label-current"><Badge value={query.data.label} kind="neutral"/><span className="muted">{date(query.data.labeled_at)}</span><button className="button small secondary" disabled={pending} onClick={remove}>Remove label</button></div>:query.error?.status===404?<p className="muted">No manual label has been recorded.</p>:query.error&&<ErrorBox error={query.error} retry={query.refresh}/>}
    <p className="fine-print">Only choose a label after independently reviewing the PR. This is optional and does not affect scan completion.</p><label className="field-label" htmlFor="manual-label">Review judgment</label><select id="manual-label" className="full-width" value={label} onChange={e=>{setLabel(e.target.value as ReviewLabel|"");setAttested(false);}}><option value="">Choose independently…</option><option value="routine_review">Routine review</option><option value="review_advised">Additional review advised</option><option value="uncertain">Uncertain — exclude from training</option></select>
    <label className="checkbox-label"><input type="checkbox" checked={attested} onChange={e=>setAttested(e.target.checked)}/>I independently reviewed the PR and am authorized to use this label for the experiment.</label><button className="button primary small" disabled={!label||!attested||pending} onClick={save}>{pending?"Saving…":"Save label"}</button>
    {message&&<Notice type="success">{message}</Notice>}<InlineError error={error}/>
  </Card>;
}
export function ScanDetail({scanId}:{scanId:string}){
  const query=useQuery<Scan>("/scans/"+scanId,4000);
  const context=useQuery<ScanContext>("/scans/"+scanId+"/context");
  const scan=query.data;
  const completed=scan?.status==="completed"||scan?.status==="partial";
  const featureQuery=useQuery<Features>(completed?"/scans/"+scanId+"/features":null);
  const [canceling,setCanceling]=useState(false),[error,setError]=useState<unknown>(null);
  async function cancel(){if(!window.confirm("Cancel this queued or running scan?"))return;setCanceling(true);setError(null);try{await api<Scan>("/scans/"+scanId+"/cancel",{method:"POST"});query.refresh();}catch(e){setError(e);}finally{setCanceling(false);}}
  const repo=context.data?.repository;
  const pr=context.data?.pull_request;
  const github=repo?safeGithub(repo.html_url):undefined;
  return <QueryContent query={query}>{data=><><Header title={pr?"PR #"+pr.number+" review":"Scan "+shortId(data.id)} subtitle={pr?.title||"Review snapshot "+shortId(data.head_sha)} back={{to:"/scans",label:"All scans"}} actions={<>{isActive(data.status)?<button className="button danger" onClick={cancel} disabled={canceling}><XCircle size={16}/>{canceling?"Canceling…":"Cancel scan"}</button>:<ReportButton scanId={data.id}/>}<a className="button secondary" href={"#/findings/"+data.id}><ShieldAlert size={16}/>Findings</a></>}/>
    <InlineError error={error}/>
    <div className="snapshot-strip"><div><GitPullRequest size={17}/>{repo?<a href={"#/repositories/"+repo.id}>{repo.full_name}</a>:shortId(data.repo_id)}</div><div><GitCommit size={17}/><span className="mono" title={data.base_sha+" → "+data.head_sha}>{shortId(data.base_sha)} → {shortId(data.head_sha)}</span></div><div className="muted">Scan {shortId(data.id)}</div>{github&&pr&&<a href={github.replace(/\/$/,"")+"/pull/"+pr.number} target="_blank" rel="noreferrer" className="text-link"><ExternalLink size={15}/>Current PR metadata</a>}</div>
    {context.error&&<Notice type="warning">Repository/PR context is unavailable. Snapshot identifiers remain visible.</Notice>}
    <div className="detail-grid"><div className="stack"><ScanLife scan={data}/>{completed&&<FilesTable scanId={scanId}/>}
    {featureQuery.data&&<FeaturePanel features={featureQuery.data}/>}
    {completed&&featureQuery.error&&<Notice type="warning">Stored features unavailable: {featureQuery.error.message}</Notice>}</div><div className="stack"><RiskPanel scanId={scanId} eligible={data.status==="completed"&&Boolean(featureQuery.data?.eligible_for_training)}/><ManualLabel scanId={scanId} eligible={data.status==="completed"&&Boolean(featureQuery.data?.eligible_for_training)}/><Card><PanelTitle title="Review findings" detail="Rule violations and evidence references"/><a href={"#/findings/"+data.id} className="button secondary full-width"><ShieldAlert size={16}/>Open findings explorer<ArrowUpRight size={15}/></a></Card></div></div>
  </>}</QueryContent>;
}
function FindingBrowser({scanId}:{scanId:string}){
  const [severity,setSeverity]=useState<Severity|"all">("all"),[page,setPage]=useState(0),[selected,setSelected]=useState<string|null>(null);
  const query=useQuery<Page<Finding>>("/scans/"+scanId+"/findings?"+pageQuery(page,15)+(severity==="all"?"":"&severity="+severity));
  const files=useQuery<Page<ScanFile>>("/scans/"+scanId+"/files?limit=100");
  const context=useQuery<ScanContext>("/scans/"+scanId+"/context");
  const scan=useQuery<Scan>("/scans/"+scanId);
  const fileMap=new Map(files.data?.items.map(f=>[f.id,f])||[]);
  const selectedItem=query.data?.items.find(item=>item.id===selected)||query.data?.items[0];
  const selectedFile=selectedItem?fileMap.get(selectedItem.file_id):undefined;
  const github=context.data?safeGithub(context.data.repository.html_url):undefined;
  const sourceUrl=github&&selectedFile&&scan.data?github.replace(/\/$/,"")+"/blob/"+encodeURIComponent(scan.data.head_sha)+"/"+selectedFile.path.split("/").map(encodeURIComponent).join("/")+"#L"+selectedItem?.start_line+"-L"+selectedItem?.end_line:undefined;
  return <><Card className="findings-browser"><PanelTitle title="Findings" detail="Static-analysis evidence in this scan" action={<Badge value={query.data?query.data.total+" findings":"Loading"} kind="neutral"/>}/><div className="filters"><label><span id="severity-label">Severity</span> <select aria-labelledby="severity-label" value={severity} onChange={e=>{setSeverity(e.target.value as Severity|"all");setPage(0);setSelected(null);}}><option value="all">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option><option value="info">Info</option></select></label></div>
    <QueryContent query={query}>{data=>data.items.length?<div className="finding-split"><div className="finding-list" aria-label="Findings list">{data.items.map(item=><button key={item.id} className={"finding-item"+(selectedItem?.id===item.id?" finding-selected":"")} aria-pressed={selectedItem?.id===item.id} onClick={()=>setSelected(item.id)}><div><Badge value={item.severity}/><span className="mono rule-id">{item.rule_id}</span></div><strong>{readable(item.category)}</strong><span className="file-caption">{fileMap.get(item.file_id)?.path||"File "+shortId(item.file_id)}:{item.start_line}</span></button>)}</div>{selectedItem&&<div className="finding-detail"><div className="finding-detail-head"><Badge value={selectedItem.severity}/><Badge value={selectedItem.review_status} kind="neutral"/><span className="mono muted">{selectedItem.rule_id}</span></div><h2>{readable(selectedItem.category)}</h2><p>{selectedItem.message}</p><div className="evidence-box"><div><Code2 size={17}/><strong>Evidence reference</strong></div><code>{selectedFile?.path||"File "+shortId(selectedItem.file_id)}</code><span>Lines {selectedItem.start_line}–{selectedItem.end_line}</span><code>{selectedItem.evidence_ref||"No stored evidence reference"}</code></div>{sourceUrl&&<a href={sourceUrl} target="_blank" rel="noreferrer" className="button secondary"><ExternalLink size={15}/>Open source on GitHub</a>}<p className="fine-print">Vindex stores line references and rule messages, not full source or diffs. Findings are heuristic and require human verification.</p><ReviewTools key={selectedItem.id} finding={selectedItem} onUpdated={query.refresh}/></div>}</div>:<Empty icon={ShieldAlert} title="No findings in this view" detail="No matching findings are persisted for this scan and severity filter."/>}</QueryContent>
    {query.data&&<Pagination data={query.data} page={page} onChange={next=>{setPage(next);setSelected(null);}}/>}</Card></>;
}
export function Findings({initialScan}:{initialScan?:string}){
  const recent=useQuery<Page<Scan>>("/scans?limit=100");
  const [selected,setSelected]=useState(initialScan||"");
  const terminal=recent.data?.items.filter(s=>s.status==="completed"||s.status==="partial")||[];
  const id=selected||terminal[0]?.id||"";
  return <><Header title="Findings explorer" subtitle="Inspect rule messages, file references and severity." actions={id&&<a className="button secondary" href={"#/scans/"+id}>Open scan<ArrowUpRight size={16}/></a>}/>
    <Card className="selection-panel"><label htmlFor="finding-scan">Scan snapshot</label><select id="finding-scan" value={id} onChange={e=>setSelected(e.target.value)}><option value="">Choose a scan</option>{id&&!terminal.some(s=>s.id===id)&&<option value={id}>{shortId(id)}</option>}{terminal.map(s=><option key={s.id} value={s.id}>{shortId(s.id)} · {s.status} · {date(s.created_at)}</option>)}</select>{recent.data&&recent.data.total>100&&<span className="muted">Showing recent scans. Open an older scan from Scans.</span>}</Card>
    {id?<FindingBrowser key={id} scanId={id}/>:recent.error?<ErrorBox error={recent.error} retry={recent.refresh}/>:recent.loading?<Loading/>:<Card><Empty title="No completed or partial scans" detail="Run a scan first to see review findings." action={<a href="#/pull-requests" className="button primary">Open pull requests</a>}/></Card>}
  </>;
}
export function Reports(){
  const [page,setPage]=useState(0);
  const query=useQuery<Page<Scan>>("/scans?"+pageQuery(page,15));
  return <><Header title="Reports" subtitle="Download a JSON snapshot of persisted scan results." actions={<Refresh onClick={query.refresh}/>}/>
    <Card><PanelTitle title="Scan reports" detail="Includes findings, features, review label and available risk score"/><QueryContent query={query}>{data=>data.items.length?<><div className="table-scroll"><table className="data-table"><thead><tr><th>Scan</th><th>State</th><th>Created</th><th>Report</th></tr></thead><tbody>{data.items.map(s=><tr key={s.id}><td><a className="table-primary mono" href={"#/scans/"+s.id}>{shortId(s.id)}</a><span className="table-secondary mono">Head {shortId(s.head_sha)}</span></td><td><Badge value={s.status}/></td><td className="muted nowrap">{date(s.created_at)}</td><td>{isActive(s.status)?<span className="muted">Awaiting completion</span>:<ReportButton scanId={s.id} compact/>}</td></tr>)}</tbody></table></div><Pagination data={data} page={page} onChange={setPage}/></>:<Empty title="No scan reports yet" detail="Complete a scan to generate its report." icon={Download}/>}</QueryContent></Card></>;
}
