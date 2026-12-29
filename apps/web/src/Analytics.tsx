import {useState} from "react";
import {GitCompareArrows,ChartNoAxesCombined,ClipboardCheck,FileCode2,ShieldAlert} from "lucide-react";
import {date,numeral,pct,shortId,useQuery} from "./api";
import {Badge,Card,Empty,Header,Notice,PanelTitle,QueryContent,Refresh,Stat} from "./ui";
import {SeverityRing} from "./Overview";
import type {Page,Repository,RepositoryAnalytics,Scan,ScanComparison} from "./types";

function Ranking({title,data}:{title:string;data:{key:string;count:number}[]}){
  const max=Math.max(1,...data.map(r=>r.count));
  return <Card><PanelTitle title={title} detail="Latest reviewable snapshot per pull request"/>{data.length?<div className="ranking-list">{data.map(row=><div key={row.key}><div><span title={row.key}>{row.key}</span><strong>{numeral(row.count)}</strong></div><div className="metric-track"><span style={{width:row.count/max*100+"%",background:"var(--teal)"}}/></div></div>)}</div>:<Empty title="No matching findings" detail="Complete a scan to populate repository analytics."/>}</Card>;
}
function Compare({repoId}:{repoId:string}){
  const scans=useQuery<Page<Scan>>("/scans?limit=100&repo_id="+repoId);
  const [before,setBefore]=useState(""),[after,setAfter]=useState(""),[comparison,setComparison]=useState<string|null>(null);
  const results=useQuery<ScanComparison>(comparison);
  const all=scans.data?.items.filter(s=>s.status==="completed"||s.status==="partial")||[];
  const base=all.find(s=>s.id===before);
  const choices=all.filter(s=>s.id!==before&&s.pr_id===base?.pr_id);
  const option=(scan:Scan)=> <option value={scan.id} key={scan.id}>{shortId(scan.id)} · {shortId(scan.head_sha)} · {date(scan.created_at)} · {scan.status}</option>;
  return <Card><PanelTitle title="Compare two scans" detail="Group-level finding counts for the same pull request" action={<GitCompareArrows size={20} className="teal"/>}/>
    <QueryContent query={scans}>{data=><>{all.length<2?<Empty title="Two reviewable scans required" detail="Scan the same PR again with a new snapshot or configuration to compare finding counts."/>:<div className="compare-controls"><label>Before<select aria-label="Before scan" value={before} onChange={e=>{setBefore(e.target.value);setAfter("");setComparison(null);}}><option value="">Choose a scan</option>{all.map(option)}</select></label><label>After<select aria-label="After scan" value={after} disabled={!base} onChange={e=>{setAfter(e.target.value);setComparison(null);}}><option value="">Choose matching PR scan</option>{choices.map(option)}</select></label><button className="button primary" disabled={!before||!after} onClick={()=>setComparison("/analytics/compare?before_scan_id="+encodeURIComponent(before)+"&after_scan_id="+encodeURIComponent(after))}>Compare scans</button></div>}{data.total>100&&<p className="fine-print">Comparison selector shows the most recent 100 scans.</p>}</>}</QueryContent>
    <QueryContent query={results}>{data=><div className="comparison-result"><Notice type="warning">{data.warning}</Notice><div className="feature-summary"><div><span>Before</span><strong>{data.before_findings}</strong></div><div><span>After</span><strong>{data.after_findings}</strong></div><div><span>Count delta</span><strong>{data.delta>0?"+":""}{data.delta}</strong></div></div>{data.groups.length?<div className="table-scroll"><table className="data-table"><thead><tr><th>File / rule</th><th>Severity</th><th>Before</th><th>After</th><th>Delta</th></tr></thead><tbody>{data.groups.map(g=><tr key={g.path+"|"+g.rule_id+"|"+g.severity}><td><span className="table-primary">{g.path}</span><span className="table-secondary mono">{g.rule_id}</span></td><td><Badge value={g.severity}/></td><td>{g.before}</td><td>{g.after}</td><td className="mono">{g.delta>0?"+":""}{g.delta}</td></tr>)}</tbody></table></div>:<Empty title="No finding groups"/>}</div>}</QueryContent>
  </Card>;
}
function RepoAnalytics({repoId}:{repoId:string}){
  const query=useQuery<RepositoryAnalytics>("/analytics/repositories/"+repoId);
  return <><QueryContent query={query}>{data=><><div className="stats-grid"><Stat label="Reviewed PRs" value={numeral(data.reviewed_pull_requests)} sub={data.pull_requests+" imported PRs"} icon={ClipboardCheck}/><Stat label="Observed coverage" value={pct(data.coverage_ratio)} sub={data.analyzed_files+" analyzed · "+data.skipped_files+" skipped"} icon={FileCode2}/><Stat label="Open findings" value={numeral(data.findings_by_review_status.open)} sub="Latest reviewable scans" icon={ShieldAlert}/><Stat label="Partial scans" value={numeral(data.partial)} sub={data.completed+" completed snapshots"} icon={ChartNoAxesCombined}/></div>
    <div className="overview-grid"><Card><PanelTitle title="Latest snapshot severity" detail="One reviewable scan per PR"/><SeverityRing data={data.findings_by_severity}/></Card><Card><PanelTitle title="Review decisions" detail="Manual annotations, not independently verified fixes"/><div className="dataset-grid">{Object.entries(data.findings_by_review_status).map(([key,count])=><div key={key}><Badge value={key} kind="neutral"/><strong>{count}</strong></div>)}</div></Card></div>
    <div className="overview-grid"><Ranking title="Most frequent rules" data={data.top_rules}/><Ranking title="Files with most findings" data={data.top_files}/></div>
    <Card><PanelTitle title="Observed scan activity" detail="Most recent 30 days with recorded completed/partial scans"/>{data.activity_days.length?<div className="activity-bars">{data.activity_days.map(day=><div className="activity-row" key={day.day}><span className="mono">{day.day}</span><div className="metric-track"><span style={{width:day.scans/Math.max(1,...data.activity_days.map(d=>d.scans))*100+"%",background:"var(--teal)"}}/></div><strong>{day.scans}</strong></div>)}</div>:<Empty title="No scan activity"/>}<p className="fine-print">{data.note}</p></Card>
  </>}</QueryContent><Compare key={repoId} repoId={repoId}/></>;
}
export function Analytics(){
  const repos=useQuery<Page<Repository>>("/repositories?limit=100");
  const [selected,setSelected]=useState("");
  const id=selected||repos.data?.items[0]?.id||"";
  return <><Header title="Analytics" subtitle="Explore the latest reviewed snapshots and compare scan results." actions={<Refresh onClick={repos.refresh}/>}/>
    <QueryContent query={repos}>{data=>data.items.length?<><Card className="selection-panel"><label htmlFor="analytics-repo">Repository</label><select id="analytics-repo" value={id} onChange={e=>setSelected(e.target.value)}>{data.items.map(repo=><option value={repo.id} key={repo.id}>{repo.full_name}</option>)}</select>{data.total>100&&<p className="fine-print">Showing up to 100 connected repositories.</p>}</Card><RepoAnalytics key={id} repoId={id}/></>:<Card><Empty title="No repositories connected" action={<a className="button primary" href="#/repositories">Connect a repository</a>}/></Card>}</QueryContent>
  </>;
}
