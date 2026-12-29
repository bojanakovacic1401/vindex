import {Activity,ArrowUpRight,Boxes,BrainCircuit,CheckCircle2,GitPullRequest,ListChecks,Plus,ScanLine,ShieldAlert} from "lucide-react";
import {date,isActive,numeral,pct,readable,shortId,useQuery} from "./api";
import {ArrowLink,Badge,Card,Empty,Header,PanelTitle,Progress,QueryContent,Refresh,Stat} from "./ui";
import {modelAvailability} from "./modelAvailability";
import {statuses,severities,type Dashboard,type Page,type Repository,type Scan,type Severity} from "./types";

const severityColors:Record<Severity,string>={high:"#f17a86",medium:"#e7b76f",low:"#48cbb4",info:"#6b8fad"};
const statusColors:Record<string,string>={completed:"#45d7bb",running:"#78a8ef",queued:"#d5af6a",partial:"#ab9de0",failed:"#ef7b88",canceled:"#53696c"};

export function ScanTable({scans,repos,showProgress=true}:{scans:Scan[];repos:Repository[];showProgress?:boolean}){
  const repositoryMap=new Map(repos.map(repo=>[repo.id,repo.full_name]));
  if(!scans.length)return <Empty icon={ScanLine} title="No scans yet" detail="Select a pull request to start your first review." action={<a href="#/pull-requests" className="button secondary">Open pull requests</a>}/>;
  return <div className="table-scroll"><table className="data-table"><thead><tr><th>Repository / scan</th><th>Status</th>{showProgress&&<th>Progress</th>}<th>Created</th><th><span className="sr-only">Open scan</span></th></tr></thead><tbody>{scans.map(scan=><tr key={scan.id}><td><a className="table-primary" href={"#/scans/"+scan.id}>{repositoryMap.get(scan.repo_id)||"Repository "+shortId(scan.repo_id)}</a><span className="table-secondary mono">{shortId(scan.id)}</span></td><td><Badge value={scan.status}/></td>{showProgress&&<td><Progress value={scan.progress}/></td>}<td className="muted nowrap">{date(scan.created_at)}</td><td><a className="row-link" href={"#/scans/"+scan.id} aria-label={"Open scan "+shortId(scan.id)}><ArrowUpRight size={17}/></a></td></tr>)}</tbody></table></div>;
}
export function SeverityRing({data}:{data:Record<Severity,number>}){
  const total=severities.reduce((s,k)=>s+data[k],0);
  let at=0;
  const stops=severities.map(key=>{const start=at;at+=total?data[key]/total*360:0;return severityColors[key]+" "+start+"deg "+at+"deg";});
  return <div className="severity-layout">
    <div className="ring-container"><div className="donut" role="img" aria-label={severities.map(k=>k+" "+data[k]).join(", ")} style={{background:total?"conic-gradient("+stops.join(",")+")":"#203337"}}><div><strong>{numeral(total)}</strong><span>Findings</span></div></div></div>
    <div className="severity-legend">{severities.map(key=><div key={key}><span className="legend-dot" style={{background:severityColors[key]}}/><span>{key}</span><strong>{numeral(data[key])}</strong><span className="muted">{total?pct(data[key]/total):"—"}</span></div>)}</div>
  </div>;
}
export function ScanDistribution({data}:{data:Dashboard["scans_by_status"]}){
  const order=["completed","running","queued","partial","failed","canceled"] as const;
  const total=statuses.reduce((s,k)=>s+data[k],0);
  return <><div className="segmented-bar" role="img" aria-label={order.map(k=>k+" "+data[k]).join(", ")}>{total?order.filter(k=>data[k]).map(k=><span key={k} title={k+": "+data[k]} style={{width:data[k]/total*100+"%",background:statusColors[k]}}/>):<span className="zero-segment"/>}</div><div className="distribution-grid">{order.map(k=><div key={k}><span className="legend-dot" style={{background:statusColors[k]}}/><span>{k}</span><strong>{numeral(data[k])}</strong></div>)}</div></>;
}
export function Overview(){
  const query=useQuery<Dashboard>("/dashboard/summary",8000);
  const repositories=useQuery<Page<Repository>>("/repositories?limit=100",15000);
  return <>
    <Header title="Overview" subtitle="Repository intelligence and review activity." actions={<><a className="button secondary" href="#/repositories"><Plus size={17}/>Add repository</a><a className="button primary" href="#/pull-requests"><ScanLine size={17}/>New scan</a></>}/>
    <QueryContent query={query}>{data=>{
      const totalScans=statuses.reduce((s,k)=>s+data.scans_by_status[k],0);
      const active=data.scans_by_status.running+data.scans_by_status.queued;
      const totalFindings=severities.reduce((s,k)=>s+data.historical_findings_by_severity[k],0);
      const labeled=data.dataset.labels.review_advised+data.dataset.labels.routine_review;
      const eligible=data.dataset.eligible_scans;
      const availability=modelAvailability(data.model.reason);
      const ready=data.model.status==="ready";
      return <>
        <div className="stats-grid">
          <Stat label="Repositories" value={numeral(data.repositories)} sub="Connected repositories" icon={Boxes}/>
          <Stat label="Pull requests" value={numeral(data.pull_requests)} sub="Imported snapshots" icon={GitPullRequest}/>
          <Stat label="Completed scans" value={numeral(data.scans_by_status.completed)} sub={active?active+" active · "+totalScans+" total":totalScans+" total scans"} icon={CheckCircle2}/>
          <Stat label="Historical findings" value={numeral(totalFindings)} sub={<><span className="severity-high-text">{data.historical_findings_by_severity.high} high severity</span> · all scans</>} icon={ShieldAlert} accent="alert-stat"/>
        </div>
        <div className="overview-grid">
          <Card className="scan-distribution"><PanelTitle title="Scan activity" detail="Lifecycle across all recorded scans" action={<ArrowLink to="/scans">View scans</ArrowLink>}/><div className="big-number">{numeral(totalScans)} <span>Total scans</span></div><ScanDistribution data={data.scans_by_status}/><div className="status-line"><Activity size={15}/>{active?active+" scan"+(active===1?"":"s")+" queued or running":"No active scans"}</div></Card>
          <Card className="severity-panel"><PanelTitle title="Finding severity" detail="Historical completed and partial scans"/><SeverityRing data={data.historical_findings_by_severity}/><div className="panel-foot"><span>Repeated scans may count the same finding.</span><ArrowLink to="/findings">Explore</ArrowLink></div></Card>
        </div>
        <div className="overview-grid lower-grid">
          <Card className="recent-panel"><PanelTitle title="Recent scans" detail="Latest persisted review jobs" action={<Refresh onClick={query.refresh}/>}/><ScanTable scans={data.recent_scans} repos={repositories.data?.items||[]}/></Card>
          <Card className="model-panel">
            <PanelTitle title="Machine learning" detail="Review-priority model" action={<BrainCircuit size={20} className="teal"/>}/>
            <div className="model-state"><span className="model-icon"><BrainCircuit size={29}/></span><div><strong>{ready?"Model available":availability.title}</strong><span>{ready?(data.model.is_demo?"Synthetic demonstration":"Manual-review dataset"):availability.subtitle}</span></div><Badge value={ready?"Ready":availability.badge} kind={ready?"completed":data.model.reason==="invalid_model"?"failed":"neutral"}/></div>
            {data.model.is_demo&&<div className="demo-note">Demo scores are not real predictive-quality evidence.</div>}
            {!ready&&<p className="model-context">{availability.detail} Static analysis and findings work independently.</p>}
            <div className="label-progress"><div><span>Training labels</span><strong>{labeled} / {eligible}</strong></div><Progress value={eligible?Math.round(labeled/eligible*100):0} label={false}/><small>{eligible?data.dataset.labels.uncertain+" uncertain · "+data.dataset.unlabeled_scans+" unlabeled":"No eligible completed Python scans yet."}</small></div>
            <a className="button secondary full-width model-cta" href="#/models"><ListChecks size={16}/>{ready?"Open ML Lab":"Set up ML model"}<ArrowUpRight size={15}/></a>
          </Card>
        </div>
      </>;
    }}</QueryContent>
  </>;
}
