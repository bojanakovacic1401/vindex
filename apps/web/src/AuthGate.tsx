import {useCallback,useEffect,useState,type FormEvent} from "react";
import {KeyRound,ShieldCheck,ArrowRight} from "lucide-react";
import {api,setAccessKey} from "./api";
import {App} from "./App";
import {Card,ErrorBox,Loading} from "./ui";
import type {AuthStatus} from "./types";

export function AuthGate(){
  const [status,setStatus]=useState<AuthStatus|null>(null),[loading,setLoading]=useState(true),[error,setError]=useState<Error|null>(null);
  const [key,setKey]=useState(""),[submitting,setSubmitting]=useState(false);
  const refresh=useCallback(async()=>{
    setLoading(true);setError(null);
    try{setStatus(await api<AuthStatus>("/auth/status"));}
    catch(e){setStatus(null);setError(e instanceof Error?e:new Error("Backend unavailable"));}
    finally{setLoading(false);}
  },[]);
  useEffect(()=>{void refresh();const handler=()=>{setAccessKey("");setStatus(s=>s?{...s,authenticated:false}:null);setError(new Error("Access key required. Enter your configured key again."));};window.addEventListener("vindex:unauthorized",handler);return()=>window.removeEventListener("vindex:unauthorized",handler);},[refresh]);
  async function login(event:FormEvent){
    event.preventDefault();setSubmitting(true);setError(null);
    setAccessKey(key);
    try{
      const next=await api<AuthStatus>("/auth/status");
      setStatus(next);
      if(!next.authenticated){setAccessKey("");setError(new Error("Access key is incorrect."));}
      else setKey("");
    }catch(e){setAccessKey("");setError(e instanceof Error?e:new Error("Could not verify access key."));}
    finally{setSubmitting(false);}
  }
  const logout=()=>{setAccessKey("");setKey("");setStatus(s=>s?{...s,authenticated:false}:null);setError(null);};
  if(loading)return <div className="gate-shell"><Loading/></div>;
  if(status?.authenticated)return <App demoMode={status.demo_mode===true} onLogout={status.enabled?logout:undefined}/>;
  return <div className="gate-shell"><Card className="gate-card"><div className="gate-brand"><ShieldCheck size={30}/><strong>vindex<span>.</span></strong></div><h1>{status?.enabled?"Workspace access":"Connect to Vindex"}</h1><p>{status?.enabled?"Enter the local access key configured on your FastAPI server. The key is held only in browser memory.":"The backend must be available before the workspace can load."}</p>
    {error&&<ErrorBox error={error}/>}
    {status?.enabled?<form className="gate-form" onSubmit={login}><label htmlFor="access-key">Access key</label><input id="access-key" type="password" value={key} onChange={e=>setKey(e.target.value)} maxLength={512} required autoComplete="off" placeholder="Enter local access key"/><button className="button primary full-width" disabled={submitting||!key}><KeyRound size={17}/>{submitting?"Verifying…":"Unlock workspace"}<ArrowRight size={16}/></button></form>:<button className="button primary full-width" onClick={()=>void refresh()}>Retry connection</button>}
  </Card></div>;
}
