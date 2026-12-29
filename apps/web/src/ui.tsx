import {useEffect,useState,type ReactNode,type ComponentType} from "react";
import {AlertCircle,ArrowLeft,ArrowRight,CheckCircle2,ChevronLeft,ChevronRight,Database,Download,LoaderCircle,RefreshCw,SearchX,X} from "lucide-react";
import {ApiError,numeral,readable,downloadReport,type Query} from "./api";
import type {Page} from "./types";

export function navigate(path:string){window.location.hash="#"+path;}
export function useRoute(){
  const get=()=>window.location.hash.slice(1)||"/";
  const [route,setRoute]=useState(get);
  useEffect(()=>{const handler=()=>{setRoute(get());window.scrollTo(0,0);};window.addEventListener("hashchange",handler);return()=>window.removeEventListener("hashchange",handler);},[]);
  return route.replace(/\/$/,"")||"/";
}

export function Badge({value,kind}:{value:string;kind?:string}){
  return <span className={"badge badge-"+(kind??value)}><i/>{readable(value)}</span>;
}
export function Header({title,subtitle,actions,back}:{title:string;subtitle?:string;actions?:ReactNode;back?:{to:string;label:string}}){
  return <header className="page-heading"><div>{back&&<a className="back-link" href={"#"+back.to}><ArrowLeft size={15}/>{back.label}</a>}
    <h1>{title}</h1>{subtitle&&<p>{subtitle}</p>}</div>{actions&&<div className="heading-actions">{actions}</div>}</header>;
}
export function Card({children,className=""}:{children:ReactNode;className?:string}){return <section className={"panel "+className}>{children}</section>;}
export function PanelTitle({title,detail,action}:{title:string;detail?:string;action?:ReactNode}){return <div className="panel-title"><div><h2>{title}</h2>{detail&&<p>{detail}</p>}</div>{action}</div>;}
export function Stat({label,value,sub,icon:Icon,accent=""}:{label:string;value:ReactNode;sub?:ReactNode;icon:ComponentType<{size?:number;className?:string}>;accent?:string}){
  return <Card className={"stat "+accent}><div className="stat-top"><span>{label}</span><span className="icon-tile"><Icon size={18}/></span></div><strong>{value}</strong>{sub&&<div className="stat-sub">{sub}</div>}</Card>;
}
export function Progress({value,label=true}:{value:number;label?:boolean}){const safe=Math.max(0,Math.min(100,value||0));return <div className="progress-wrap"><div role="progressbar" aria-valuenow={safe} aria-valuemin={0} aria-valuemax={100} className="progress-track"><span style={{width:safe+"%"}}/></div>{label&&<span className="mono">{safe}%</span>}</div>;}
export function Empty({title,detail,action,icon:Icon=SearchX}:{title:string;detail?:string;action?:ReactNode;icon?:ComponentType<{size?:number}>}){
  return <div className="empty"><span className="empty-icon"><Icon size={23}/></span><strong>{title}</strong>{detail&&<p>{detail}</p>}{action}</div>;
}
export function Loading(){return <div className="loading" role="status"><LoaderCircle size={18} className="spin"/>Loading workspace data…</div>;}
export function ErrorBox({error,retry}:{error:Error|string;retry?:()=>void}){return <div className="notice notice-error" role="alert"><AlertCircle size={18}/><div><strong>Unable to complete request</strong><p>{typeof error==="string"?error:error.message}</p></div>{retry&&<button className="button small secondary" onClick={retry}>Retry</button>}</div>;}
export function QueryContent<T>({query,children}:{query:Query<T>;children:(data:T)=>ReactNode}){
  if(query.loading && query.data===undefined) return <Loading/>;
  if(query.data===undefined) return query.error?<ErrorBox error={query.error} retry={query.refresh}/>:null;
  return <>{query.error&&<ErrorBox error={"Showing last loaded data. "+query.error.message} retry={query.refresh}/>}
    {children(query.data)}</>;
}
export function Refresh({onClick}:{onClick:()=>void}){return <button className="button secondary" onClick={onClick}><RefreshCw size={16}/>Refresh</button>;}
export function Pagination<T>({page,onChange,data}:{page:number;onChange:(page:number)=>void;data:Page<T>}){
  return <div className="pagination"><span>{data.total?numeral(data.offset+1)+"–"+numeral(Math.min(data.offset+data.items.length,data.total)):"0"} of {numeral(data.total)}</span><div><button className="icon-button" aria-label="Previous page" disabled={page===0} onClick={()=>onChange(page-1)}><ChevronLeft size={18}/></button><button className="icon-button" aria-label="Next page" disabled={data.offset+data.limit>=data.total} onClick={()=>onChange(page+1)}><ChevronRight size={18}/></button></div></div>;
}
export function Notice({children,type="info"}:{children:ReactNode;type?:"info"|"warning"|"success"}){
  return <div className={"notice notice-"+type}>{type==="success"?<CheckCircle2 size={18}/>:<AlertCircle size={18}/>}<div>{children}</div></div>;
}
export function ReportButton({scanId,disabled=false,compact=false}:{scanId:string;disabled?:boolean;compact?:boolean}){
  const [pending,setPending]=useState(false),[error,setError]=useState<string|null>(null);
  async function run(){setPending(true);setError(null);try{await downloadReport(scanId);}catch(e){setError(e instanceof Error?e.message:"Download failed.");}finally{setPending(false);}}
  return <div className="download-action"><button className={"button secondary"+(compact?" small":"")} disabled={disabled||pending} onClick={run}>{pending?<LoaderCircle size={16} className="spin"/>:<Download size={16}/>}JSON report</button>{error&&<span role="alert" className="inline-error">{error}</span>}</div>;
}
export function ArrowLink({to,children}:{to:string;children:ReactNode}){return <a className="link-action" href={"#"+to}>{children}<ArrowRight size={15}/></a>;}
export function NoModel({reason}:{reason?:string}){
  return <Empty icon={Database} title="No active model" detail={reason==="demo_model_disabled"?"Demo model is disabled. Enable it explicitly for local demonstration.":"Train and select a local model artifact to view scores and metrics."}/>;
}
export function InlineError({error}:{error:unknown}){return error?<ErrorBox error={error instanceof ApiError||error instanceof Error?error:String(error)}/>:null;}
