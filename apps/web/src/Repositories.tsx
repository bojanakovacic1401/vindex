import {useState,type FormEvent} from "react";
import {ArrowUpRight,Box,ExternalLink,GitBranch,GitPullRequest,GitFork,Plus,RefreshCw,ScanLine} from "lucide-react";
import {api,ApiError,date,numeral,pageQuery,safeGithub,shortId,useQuery} from "./api";
import {Badge,Card,Empty,Header,InlineError,navigate,Notice,Pagination,PanelTitle,QueryContent,Refresh} from "./ui";
import type {Page,PullRequest,Repository,Scan,SyncResult} from "./types";

const PAGE=12;
function AddRepo({onDone}:{onDone:(repo:Repository)=>void}){
  const [url,setUrl]=useState(""),[pending,setPending]=useState(false),[error,setError]=useState<unknown>(null);
  async function submit(event:FormEvent){event.preventDefault();setPending(true);setError(null);
    try{const repo=await api<Repository>("/repositories",{method:"POST",body:JSON.stringify({url:url.trim()})});setUrl("");onDone(repo);}
    catch(e){setError(e);}finally{setPending(false);}
  }
  return <Card className="import-panel"><div className="import-heading"><span className="icon-tile"><GitFork size={22}/></span><div><h2>Connect a repository</h2><p>Import a public GitHub repository for read-only review.</p></div></div><form className="import-form" onSubmit={submit}><label className="sr-only" htmlFor="repo-url">Public GitHub repository URL</label><input id="repo-url" type="url" placeholder="https://github.com/owner/repository" value={url} onChange={e=>setUrl(e.target.value)} required maxLength={250}/><button className="button primary" disabled={pending||!url.trim()}><Plus size={17}/>{pending?"Connecting…":"Connect repository"}</button></form><InlineError error={error}/></Card>;
}
export function Repositories(){
  const [page,setPage]=useState(0);
  const query=useQuery<Page<Repository>>("/repositories?"+pageQuery(page,PAGE));
  return <><Header title="Repositories" subtitle="Connected public GitHub projects." actions={<Refresh onClick={query.refresh}/>}/>
  <AddRepo onDone={repo=>navigate("/repositories/"+repo.id)}/>
  <QueryContent query={query}>{data=><><div className="section-heading"><h2>Connected projects</h2><span className="muted">{numeral(data.total)} repositories</span></div>{data.items.length?<div className="repo-grid">{data.items.map(repo=><Card key={repo.id} className="repository-card"><div className="repo-card-top"><span className="repo-icon"><Box size={23}/></span><Badge value="Public" kind="neutral"/></div><h3><a href={"#/repositories/"+repo.id}>{repo.full_name}</a></h3><p>{repo.description||"No description provided."}</p><div className="repo-meta"><span><GitBranch size={15}/>{repo.default_branch}</span><span>{repo.last_synced_at?"Synced":"Not synchronized"}</span></div><div className="repo-card-foot"><span className="muted">{repo.last_synced_at?date(repo.last_synced_at):"Sync pull requests to begin"}</span><a href={"#/repositories/"+repo.id} aria-label={"Open "+repo.full_name} className="row-link"><ArrowUpRight size={18}/></a></div></Card>)}</div>:<Card><Empty title="No repositories connected" detail="Paste a public GitHub repository URL above." icon={GitFork}/></Card>}<Pagination data={data} page={page} onChange={setPage}/></>}</QueryContent>
  </>;
}
export function RepoPullRequestTable({repo}:{repo:Repository}){
  const [filter,setFilter]=useState("all"),[page,setPage]=useState(0),[maxFiles,setMaxFiles]=useState(10);
  const [syncing,setSyncing]=useState(false),[syncResult,setSyncResult]=useState<SyncResult|null>(null),[error,setError]=useState<unknown>(null),[pending,setPending]=useState<string|null>(null);
  const query=useQuery<Page<PullRequest>>("/repositories/"+repo.id+"/prs?state="+filter+"&"+pageQuery(page,15));
  const repoLink=safeGithub(repo.html_url);
  async function sync(){setSyncing(true);setError(null);setSyncResult(null);try{const result=await api<SyncResult>("/repositories/"+repo.id+"/prs/sync?limit=100",{method:"POST"});setSyncResult(result);setPage(0);query.refresh();}catch(e){setError(e);}finally{setSyncing(false);}}
  async function scan(pr:PullRequest){setPending(pr.id);setError(null);
    try{const result=await api<Scan>("/scans",{method:"POST",body:JSON.stringify({repo_id:repo.id,pr_id:pr.id,max_python_files:maxFiles})});navigate("/scans/"+result.id);}
    catch(e){if(e instanceof ApiError&&e.status===503&&typeof e.body==="object"&&e.body!==null&&"id" in e.body&&"status" in e.body&&typeof e.body.id==="string"&&e.body.status==="failed"){navigate("/scans/"+e.body.id);}else setError(e);}
    finally{setPending(null);}
  }
  return <Card className="pr-panel"><PanelTitle title="Pull requests" detail={"Review changes in "+repo.full_name} action={<button className="button secondary" disabled={syncing} onClick={sync}><RefreshCw size={16} className={syncing?"spin":""}/>{syncing?"Synchronizing…":"Sync pull requests"}</button>}/>
    {syncResult&&<Notice type="success">{syncResult.processed} processed · {syncResult.created} new · {syncResult.updated} updated. {syncResult.has_more?"Only the first 100 pull requests were imported.":""}</Notice>}
    <InlineError error={error}/>
    <div className="filters"><label><span id="pr-status-label">Status</span> <select aria-labelledby="pr-status-label" value={filter} onChange={e=>{setFilter(e.target.value);setPage(0);}}><option value="all">All states</option><option value="open">Open</option><option value="closed">Closed</option></select></label><label><span id="pr-limit-label">Python file limit</span> <select aria-labelledby="pr-limit-label" value={maxFiles} onChange={e=>setMaxFiles(Number(e.target.value))}><option value={5}>5 files</option><option value={10}>10 files</option><option value={20}>20 files</option></select></label><span className="filter-note">Scans are read-only.</span></div>
    <QueryContent query={query}>{data=>data.items.length?<><div className="table-scroll"><table className="data-table pr-table"><thead><tr><th>Pull request</th><th>State</th><th>Branches</th><th>Updated</th><th>Review</th></tr></thead><tbody>{data.items.map(pr=><tr key={pr.id}><td><div className="pr-title"><span className="pr-number">#{pr.number}</span><strong>{pr.title}</strong></div><div className="table-secondary">{pr.author_login||"Unknown author"} · <span className="mono">{shortId(pr.head_sha)}</span>{repoLink&&<a href={repoLink.replace(/\/$/,"")+"/pull/"+pr.number} target="_blank" rel="noreferrer" className="text-link"><ExternalLink size={13}/>GitHub</a>}</div></td><td><Badge value={pr.draft?"draft":pr.state} kind={pr.draft?"pending":pr.state==="open"?"completed":"neutral"}/></td><td><div className="branch-pair mono">{pr.head_ref}<span> → </span>{pr.base_ref}</div></td><td className="nowrap muted">{date(pr.updated_at)}</td><td><button className="button primary small" disabled={pending!==null} onClick={()=>scan(pr)}><ScanLine size={15}/>{pending===pr.id?"Starting…":"Run scan"}</button></td></tr>)}</tbody></table></div><Pagination data={data} page={page} onChange={setPage}/></>:<Empty icon={GitPullRequest} title="No pull requests in this view" detail="Synchronize the repository or change the state filter." action={<button className="button secondary" disabled={syncing} onClick={sync}><RefreshCw size={15}/>Sync now</button>}/>}</QueryContent>
  </Card>;
}
export function RepositoryDetail({repoId}:{repoId:string}){
  const query=useQuery<Repository>("/repositories/"+repoId);
  return <QueryContent query={query}>{repo=><><Header title={repo.full_name} subtitle={repo.description||"Public repository"} back={{to:"/repositories",label:"Repositories"}} actions={safeGithub(repo.html_url)&&<a className="button secondary" href={safeGithub(repo.html_url)} target="_blank" rel="noreferrer"><ExternalLink size={16}/>GitHub</a>}/>
    <div className="repo-detail-meta"><Card><div className="meta-label">Default branch</div><strong><GitBranch size={17}/>{repo.default_branch}</strong></Card><Card><div className="meta-label">Connected</div><strong>{date(repo.connected_at)}</strong></Card><Card><div className="meta-label">Last synchronized</div><strong>{date(repo.last_synced_at)}</strong></Card></div><RepoPullRequestTable repo={repo} key={repo.id}/></>}</QueryContent>;
}
export function PullRequests({initialRepo}:{initialRepo?:string}){
  const repos=useQuery<Page<Repository>>("/repositories?limit=100");
  const [chosen,setChosen]=useState(initialRepo||"");
  const id=chosen||repos.data?.items[0]?.id||"";
  const repoQuery=useQuery<Repository>(id?"/repositories/"+id:null);
  return <><Header title="Pull requests" subtitle="Select a repository, synchronize changes and launch a code review."/>
  <QueryContent query={repos}>{data=>data.items.length||initialRepo?<><Card className="selection-panel"><label htmlFor="pr-repo">Repository</label><select id="pr-repo" value={id} onChange={e=>setChosen(e.target.value)}>{!data.items.some(r=>r.id===id)&&id&&<option value={id}>{repoQuery.data?.full_name||shortId(id)}</option>}{data.items.map(repo=><option value={repo.id} key={repo.id}>{repo.full_name}</option>)}</select>{data.total>100&&<span className="muted">Showing the first 100. Open another project via Repositories.</span>}</Card><QueryContent query={repoQuery}>{repo=><RepoPullRequestTable key={repo.id} repo={repo}/>}</QueryContent></>:<Card><Empty title="Connect a repository first" detail="Import a public GitHub project to discover pull requests." action={<a className="button primary" href="#/repositories"><Plus size={16}/>Connect repository</a>}/></Card>}</QueryContent>
  </>;
}
