import {useEffect,useState} from "react";
import {Activity,BookOpen,Boxes,BrainCircuit,ChevronRight,CircleDot,FileJson,GitPullRequest,LayoutDashboard,Menu,ScanLine,ShieldAlert,X,ChartNoAxesCombined,LogOut} from "lucide-react";
import {useQuery} from "./api";
import {Badge,Card,Empty,useRoute} from "./ui";
import {Overview} from "./Overview";
import {Repositories,RepositoryDetail,PullRequests} from "./Repositories";
import {Scans,ScanDetail,Findings,Reports} from "./Scans";
import {Models} from "./Models";
import {Analytics} from "./Analytics";

const navigation=[
  {label:"Overview",path:"/",icon:LayoutDashboard},
  {label:"Repositories",path:"/repositories",icon:Boxes},
  {label:"Pull requests",path:"/pull-requests",icon:GitPullRequest},
  {label:"Scans",path:"/scans",icon:ScanLine},
  {label:"Findings",path:"/findings",icon:ShieldAlert},
  {label:"Analytics",path:"/analytics",icon:ChartNoAxesCombined},
  {label:"ML Lab",path:"/models",icon:BrainCircuit},
  {label:"Reports",path:"/reports",icon:FileJson},
];
function Brand(){return <a href="#/" className="brand"><span className="brand-icon"><svg width="30" height="30" viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M3 7L15.8 26 29 7H21.4L15.8 16 10.2 7H3Z" fill="currentColor"/><path d="M13 7H19L16 11.5 13 7Z" fill="currentColor" opacity=".45"/></svg></span><span><strong>vindex<span className="brand-dot">.</span></strong><small>CODE INTELLIGENCE</small></span></a>;}
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function App({onLogout,demoMode=false}:{onLogout?:()=>void;demoMode?:boolean}){
  const route=useRoute(),[menu,setMenu]=useState(false);
  const health=useQuery<{status:string}>("/health",10000);
  const ready=useQuery<{status:string;database:string}>("/ready",10000);
  const queue=useQuery<{status:string;queued_jobs:number}>("/scans/queue/health",10000);
  useEffect(()=>setMenu(false),[route]);
  useEffect(()=>{const handler=(event:KeyboardEvent)=>{if(event.key==="Escape")setMenu(false);};window.addEventListener("keydown",handler);return()=>window.removeEventListener("keydown",handler);},[]);
  const parts=route.split("/").filter(Boolean);
  const section=parts[0]||"";
  const validId=parts[1]&&uuid.test(parts[1])?parts[1]:undefined;
  const selected=navigation.find(n=>n.path==="/"+section)||navigation[0];
  const apiOnline=!health.error&&health.data?.status==="healthy";
  const databaseOnline=!ready.error&&ready.data?.status==="ready";
  const queueOnline=!queue.error&&queue.data?.status==="ready";
  const apiState=health.loading?"Connecting":apiOnline?"API online":"API offline";
  let view;
  if(parts.length===0)view=<Overview/>;
  else if(section==="repositories"&&parts.length===1)view=<Repositories/>;
  else if(section==="repositories"&&validId&&parts.length===2)view=<RepositoryDetail key={validId} repoId={validId}/>;
  else if(section==="pull-requests"&&parts.length===1)view=<PullRequests/>;
  else if(section==="pull-requests"&&validId&&parts.length===2)view=<PullRequests key={validId} initialRepo={validId}/>;
  else if(section==="scans"&&parts.length===1)view=<Scans/>;
  else if(section==="scans"&&validId&&parts.length===2)view=<ScanDetail key={validId} scanId={validId}/>;
  else if(section==="findings"&&(parts.length===1||parts.length===2&&validId))view=<Findings key={validId||"all"} initialScan={validId}/>;
  else if(section==="analytics"&&parts.length===1)view=<Analytics/>;
  else if(section==="models"&&parts.length===1)view=<Models/>;
  else if(section==="reports"&&parts.length===1)view=<Reports/>;
  else view=<Card><Empty title="Page not found" detail="Return to the workspace or select a scan from the scan list." action={<a href="#/" className="button primary">Overview</a>}/></Card>;
  return <div className="app-shell">
    <a className="skip-to-content" href="#main-content" onClick={e=>{e.preventDefault();document.getElementById("main-content")?.focus();}}>Skip to content</a>
    {menu&&<button className="mobile-scrim" onClick={()=>setMenu(false)} aria-label="Close navigation"/>}
    <aside className={"sidebar"+(menu?" mobile-open":"")}>
      <div className="sidebar-brand"><Brand/><button className="icon-button mobile-close" aria-label="Close navigation" onClick={()=>setMenu(false)}><X size={19}/></button></div>
      <div className="nav-group-label">WORKSPACE</div>
      <nav aria-label="Main navigation">{navigation.map(({label,path,icon:Icon})=><a key={path} href={"#"+path} aria-current={selected.path===path?"page":undefined} aria-label={label} title={label} className={"nav-link"+(selected.path===path?" nav-active":"")}><Icon size={19}/><span>{label}</span>{selected.path===path&&<ChevronRight size={14} className="nav-chevron"/>}</a>)}</nav>
      <div className="sidebar-footer">
        <div className="service-card"><div className="service-title"><Activity size={15}/><strong>{demoMode?"Demo services":"Local services"}</strong></div><div><span>API</span><i className={"service-dot "+(apiOnline?"up":"down")}/></div><div><span>Database</span><i className={"service-dot "+(databaseOnline?"up":"down")}/></div><div><span>{demoMode?"Fixture queue":"Redis queue"}</span><i className={"service-dot "+(queueOnline?"up":"down")}/></div></div>
        <a href="/docs" target="_blank" rel="noreferrer" className="docs-link"><BookOpen size={16}/>API documentation<ChevronRight size={13}/></a>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div className="topbar-left"><button className="icon-button menu-toggle" aria-label="Open navigation" aria-expanded={menu} onClick={()=>setMenu(!menu)}><Menu size={22}/></button><span className="workspace-symbol"><CircleDot size={17}/></span><span className="top-workspace">Workspace</span><ChevronRight size={14} className="top-chevron"/><span className="top-current">{selected.label}</span></div><div className="topbar-right"><span className="local-text">{demoMode?"Demo workspace":"Local environment"}</span>{onLogout&&<button className="icon-button" title="Lock workspace" aria-label="Lock workspace" onClick={onLogout}><LogOut size={16}/></button>}<Badge value={apiState} kind={health.loading?"pending":apiOnline?"completed":"failed"}/></div></header>
      <main className="content" id="main-content" tabIndex={-1}>{demoMode&&<div className="demo-banner" role="note"><span className="demo-dot"/> <strong>Isolated demo</strong><span>Synthetic repositories and model · Temporary data · No live GitHub or Redis</span></div>}{view}</main>
    </div>
  </div>;
}
