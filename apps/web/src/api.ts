import {useCallback,useEffect,useState} from "react";

// Memory only; never store the shared key in localStorage, URLs or Git.
let accessKey = "";
export function setAccessKey(value:string){accessKey=value;}
function accessHeaders():Record<string,string>{return accessKey?{Authorization:"Bearer "+accessKey}:{};}
function notifyUnauthorized(status:number){if(status===401)window.dispatchEvent(new Event("vindex:unauthorized"));}


export class ApiError extends Error {
  status:number;
  code:string;
  body:unknown;
  constructor(status:number,code:string,message:string,body:unknown=null){
    super(message);this.name="ApiError";this.status=status;this.code=code;this.body=body;
  }
}

function describeError(status:number, body:unknown):ApiError {
  const response=body && typeof body==="object" ? body as Record<string,unknown> : {};
  const error=response.error && typeof response.error==="object" ? response.error as Record<string,unknown> : {};
  const detail=response.detail;
  const message=typeof error.message==="string" ? error.message :
    typeof detail==="string" ? detail :
    Array.isArray(detail) ? detail.map(item=>item && typeof item.msg==="string" ? item.msg : "Invalid field").join("; ") :
    typeof response.error_code==="string" ? response.error_code.replaceAll("_"," ") :
    status===502 || status===504 ? "The API service could not be reached." :
    "Request failed. Check the API and try again.";
  return new ApiError(status, typeof error.code==="string" ? error.code : typeof response.error_code==="string" ? response.error_code : "request_failed",message,body);
}

export async function api<T>(path:string, options:RequestInit={}):Promise<T> {
  let response:Response;
  try {
    response=await fetch(path.startsWith("/health") || path.startsWith("/ready") ? path : "/api/v1"+path,{
      ...options,headers:{Accept:"application/json",...accessHeaders(),...(options.body?{"Content-Type":"application/json"}:{}),...options.headers},
      cache:"no-store",
    });
  } catch(error) {
    if(error instanceof DOMException && error.name==="AbortError") throw error;
    throw new ApiError(0,"network_unavailable","Cannot reach Vindex API. Start FastAPI on port 8000.");
  }
  notifyUnauthorized(response.status);
  if(response.status===204) return undefined as T;
  let body:unknown;
  try { body=await response.json(); }
  catch {
    if(!response.ok) throw describeError(response.status,null);
    throw new ApiError(response.status,"invalid_response","The API did not return JSON. Check the Vite proxy configuration.");
  }
  if(!response.ok) throw describeError(response.status,body);
  return body as T;
}

interface QueryState<T> {path:string|null;data:T|undefined;error:ApiError|null;loading:boolean}
export function useQuery<T>(path:string|null,pollMs=0){
  const [state,setState]=useState<QueryState<T>>({path,data:undefined,error:null,loading:Boolean(path)});
  const [revision,setRevision]=useState(0);
  const refresh=useCallback(()=>setRevision(x=>x+1),[]);
  useEffect(()=>{
    let alive=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    let controller:AbortController|undefined;
    if(!path) {
      setState({path:null,data:undefined,error:null,loading:false});
      return;
    }
    setState(old=>old.path===path ? {...old,error:null,loading:old.data===undefined} :
      {path,data:undefined,error:null,loading:true});
    async function run(){
      controller=new AbortController();
      try {
        const data=await api<T>(path!,{signal:controller.signal});
        if(alive) setState({path,data,error:null,loading:false});
      } catch(err){
        if(alive && !(err instanceof DOMException && err.name==="AbortError")){
          const error=err instanceof ApiError ? err : new ApiError(0,"request_failed","Request failed.");
          setState(old=>({path,data:old.path===path?old.data:undefined,error,loading:false}));
        }
      } finally {
        if(alive && pollMs>0) timer=setTimeout(run,pollMs);
      }
    }
    void run();
    return ()=>{alive=false;controller?.abort();if(timer) clearTimeout(timer);};
  },[path,pollMs,revision]);
  return {...(state.path===path?state:{path,data:undefined,error:null,loading:Boolean(path)}),refresh};
}
export type Query<T>=ReturnType<typeof useQuery<T>>;
export const pageQuery=(page:number,limit:number)=>"limit="+limit+"&offset="+page*limit;
export const isActive=(status:string)=>status==="queued"||status==="running";
export const readable=(value:string)=>value.replaceAll("_"," ").replaceAll("-"," ");
export const shortId=(value:string)=>value.slice(0,8);
export const numeral=(value:number)=>new Intl.NumberFormat("en-US").format(value);
export const pct=(value:number|null|undefined,digits=0)=>value==null?"N/A":(value*100).toFixed(digits)+"%";
export function date(value:string|null|undefined){ if(!value)return "—";const d=new Date(value);return Number.isNaN(d.valueOf())?"—":new Intl.DateTimeFormat("en-GB",{dateStyle:"medium",timeStyle:"short"}).format(d); }
export function safeGithub(url:string):string|undefined{try{const parsed=new URL(url);return parsed.protocol==="https:"&&parsed.hostname==="github.com"&&!parsed.username&&!parsed.password?parsed.href:undefined;}catch{return undefined;}}
export async function downloadReport(scanId:string){
  let response:Response;
  try {response=await fetch("/api/v1/scans/"+encodeURIComponent(scanId)+"/export",{cache:"no-store",headers:accessHeaders()});}
  catch {throw new ApiError(0,"network_unavailable","Could not reach the report service.");}
  notifyUnauthorized(response.status);
  if(!response.ok){let body:unknown=null;try{body=await response.json();}catch{}throw describeError(response.status,body);}
  const blob=await response.blob(),url=URL.createObjectURL(blob);
  const link=document.createElement("a");link.href=url;link.download="vindex-scan-"+scanId+".json";document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
