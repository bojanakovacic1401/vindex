import {useState} from "react";
import {BarChart3,BrainCircuit,Copy,Database,GitFork,Target} from "lucide-react";
import {date,numeral,pct,readable,shortId,useQuery} from "./api";
import {Badge,Card,Header,Notice,PanelTitle,Progress,QueryContent,Refresh,Stat} from "./ui";
import {modelAvailability} from "./modelAvailability";
import type {DatasetSummary,Metrics,ModelCard,ModelList} from "./types";

function DatasetPanel({dataset}:{dataset:DatasetSummary}){
  const reviewed=dataset.labels.routine_review+dataset.labels.review_advised;
  const total=dataset.eligible_scans;
  return <Card><PanelTitle title="Label collection" detail="Eligible completed scans · before snapshot deduplication"/><div className="dataset-head"><div><strong>{numeral(reviewed)}</strong><span> usable labels</span></div><span className="muted">{total} eligible scans</span></div><Progress value={total?Math.round(reviewed/total*100):0} label={false}/><div className="dataset-grid">{[
      ["Routine review",dataset.labels.routine_review,"completed"],["Review advised",dataset.labels.review_advised,"partial"],["Uncertain",dataset.labels.uncertain,"pending"],["Unlabeled",dataset.unlabeled_scans,"neutral"],
    ].map(([label,count,kind])=><div key={String(label)}><Badge value={String(label)} kind={String(kind)}/><strong>{numeral(Number(count))}</strong></div>)}</div><p className="fine-print">Labels are collected independently from scan details. Export and training run offline via Python CLI.</p></Card>;
}
function Confusion({metrics}:{metrics:Metrics}){
  const matrix=metrics.confusion_matrix;
  return <Card><PanelTitle title="Confusion matrix" detail={"Holdout test · "+metrics.samples+" samples"}/><div className="matrix-axis">Predicted</div><div className="matrix"><div className="matrix-label axis-caption">Actual</div><div className="matrix-label">Routine</div><div className="matrix-label">Advised</div><div className="matrix-label">Routine</div><div className="matrix-cell correct"><strong>{matrix[0]?.[0]??"—"}</strong><span>True negative</span></div><div className="matrix-cell incorrect"><strong>{matrix[0]?.[1]??"—"}</strong><span>False positive</span></div><div className="matrix-label">Advised</div><div className="matrix-cell incorrect"><strong>{matrix[1]?.[0]??"—"}</strong><span>False negative</span></div><div className="matrix-cell correct"><strong>{matrix[1]?.[1]??"—"}</strong><span>True positive</span></div></div></Card>;
}
function Baselines({model}:{model:ModelCard}){
  const models=[["Logistic regression",model.report.holdout_metrics],...Object.entries(model.report.baselines_holdout).map(([name,metric])=>[readable(name),metric] as [string,Metrics])] as [string,Metrics][];
  return <Card><PanelTitle title="Baseline comparison" detail="Macro F1 · same held-out repositories"/><div className="baseline-list">{models.map(([name,metric],i)=><div key={name}><div><span>{name}</span><strong>{pct(metric.macro_f1,1)}</strong></div><div className="metric-track"><span style={{width:metric.macro_f1*100+"%",background:i===0?"var(--teal)":"#526e73"}}/></div></div>)}</div><div className="table-scroll"><table className="data-table compact-table"><thead><tr><th>Model</th><th>Accuracy</th><th>Recall (advised)</th></tr></thead><tbody>{models.map(([name,metric])=><tr key={name}><td>{name}</td><td>{pct(metric.accuracy,1)}</td><td>{pct(metric.classes.review_advised.recall,1)}</td></tr>)}</tbody></table></div></Card>;
}
function ModelExperiment({model}:{model:ModelCard}){
  const report=model.report,metrics=report.holdout_metrics;
  const [showFeatures,setShowFeatures]=useState(false);
  return <>{model.is_demo&&<Notice type="warning"><strong>Synthetic demo experiment.</strong> These metrics demonstrate the training pipeline, not performance on real GitHub reviews.</Notice>}
    <div className="model-header-strip"><span className="model-icon"><BrainCircuit size={25}/></span><div><strong>Logistic regression</strong><span>Version <code title={model.model_version}>{shortId(model.model_version)}</code> · Scikit-learn {model.sklearn_version}</span></div><Badge value={model.is_demo?"Synthetic demo":"Manual review"} kind={model.is_demo?"partial":"completed"}/></div>
    <div className="stats-grid"><Stat label="Holdout accuracy" value={pct(metrics.accuracy,1)} sub={metrics.samples+" test samples"} icon={Target}/><Stat label="Macro F1" value={pct(metrics.macro_f1,1)} sub="Both review classes" icon={BarChart3}/><Stat label="ROC AUC" value={metrics.roc_auc?.toFixed(3)??"N/A"} sub="Held-out repositories" icon={ActivityIcon}/><Stat label="Dataset rows" value={numeral(report.dataset_rows)} sub={report.repository_groups+" repository groups"} icon={Database}/></div>
    <div className="overview-grid"><Confusion metrics={metrics}/><Baselines model={model}/></div>
    <div className="overview-grid"><Card><PanelTitle title="Dataset split" detail="Repository-disjoint partitions"/><div className="split-chart">{["train","validation","test"].map((part,i)=>{const value=report.split[part];if(!value)return null;return <div key={part}><div><span>{part}</span><strong>{value.samples} rows</strong></div><div className="metric-track"><span style={{width:value.samples/report.dataset_rows*100+"%",background:["var(--teal)","#83a9e6","#d9b27a"][i]}}/></div><small>{value.repo_groups.length} repository groups · {value.positive} advised</small></div>;})}</div></Card>
    <Card><PanelTitle title="Class performance" detail="Precision, recall and F1 on holdout"/><div className="table-scroll"><table className="data-table"><thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>{Object.entries(metrics.classes).map(([name,m])=><tr key={name}><td>{readable(name)}<span className="table-secondary">n = {m.support}</span></td><td>{pct(m.precision,1)}</td><td>{pct(m.recall,1)}</td><td>{pct(m.f1,1)}</td></tr>)}</tbody></table></div><div className="detail-list"><div><span>Average precision</span><strong>{metrics.pr_auc_average_precision?.toFixed(3)??"N/A"}</strong></div><div><span>Brier score</span><strong>{metrics.brier_score.toFixed(3)}</strong></div><div><span>Validation threshold</span><strong>{model.threshold.toFixed(2)}</strong></div></div></Card></div>
    <Card><PanelTitle title="Score reliability" detail="Observed positive fraction versus mean score · not calibrated"/><div className="reliability-legend"><span><i className="legend-dot" style={{background:"var(--teal)"}}/>Mean score</span><span><i className="legend-dot" style={{background:"var(--amber)"}}/>Observed fraction</span></div><div className="calibration-list">{report.holdout_calibration_bins.map(bin=><div className="calibration-row" key={bin.range.join("-")}><span className="mono">{bin.range[0].toFixed(1)}–{bin.range[1].toFixed(1)}</span><div><div className="metric-track"><span style={{width:bin.mean_score*100+"%",background:"var(--teal)"}}/></div><div className="metric-track"><span style={{width:bin.positive_fraction*100+"%",background:"var(--amber)"}}/></div></div><span className="mono">{pct(bin.mean_score)} / {pct(bin.positive_fraction)}</span><span className="muted">n={bin.samples}</span></div>)}</div></Card>
    <Card><PanelTitle title="Model card" detail="Reproducibility and limitations" action={<GitFork size={19} className="teal"/>}/><div className="detail-list model-detail-list"><div><span>Target</span><strong>{report.target}</strong></div><div><span>Scope</span><strong>{report.scope}</strong></div><div><span>Dataset hash</span><strong className="mono hash-value" title={model.dataset_sha256}>{model.dataset_sha256}</strong></div><div><span>Created</span><strong>{date(model.created_at)}</strong></div><div><span>Seed</span><strong>{model.seed}</strong></div><div><span>Feature schema</span><strong className="mono">{model.feature_schema}</strong></div></div><button className="button secondary small" onClick={()=>setShowFeatures(!showFeatures)}>{showFeatures?"Hide":"Show"} {model.feature_names.length} input features</button>{showFeatures&&<div className="feature-chips">{model.feature_names.map(f=><span key={f} className="feature-chip">{f}</span>)}</div>}<h3 className="subheading">Limitations</h3><ul className="limitation-list">{report.limitations.map((text,index)=><li key={index}>{text}</li>)}</ul></Card>
  </>;
}
function ActivityIcon({size}:{size?:number}){return <BarChart3 size={size}/>;}
const demoCommands=String.raw`.\.venv\Scripts\python.exe -m pip install -r apps/api/requirements-ml.txt
.\.venv\Scripts\python.exe -m packages.ml.cli demo --output data/ml/demo-dataset.json
.\.venv\Scripts\python.exe -m packages.ml.cli train --dataset data/ml/demo-dataset.json --output data/ml/demo-model.json --allow-demo

$env:ML_MODEL_PATH = "data/ml/demo-model.json"
$env:ML_ALLOW_DEMO_MODEL = "true"
$env:RAG_ENABLE_OLLAMA = "false"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --reload`;

function ModelSetup({reason}:{reason?:string}){
  const state=modelAvailability(reason);
  const [copyState,setCopyState]=useState("");
  async function copy(){
    try { await navigator.clipboard.writeText(demoCommands);setCopyState("Copied."); }
    catch { setCopyState("Select the commands and copy manually."); }
  }
  return <Card><PanelTitle title={state.title} detail="Scans and findings remain available without a trained model." action={<Badge value={state.badge} kind={reason==="invalid_model"?"failed":"neutral"}/>}/>
    <p className="model-context">{state.detail} No Ollama, external LLM or paid API is required for ML training or inference.</p>
    <div className="ml-setup-grid">
      <div className="ml-setup-card"><h3>Try the synthetic demo</h3><p>Use a clearly synthetic dataset to exercise training and scoring. Demo metrics are not evidence of performance on real GitHub PRs.</p><p>Stop the API first. From the project root in PowerShell, run the commands below. If your demo files already exist, reuse them or choose new filenames.</p><pre tabIndex={0}><code>{demoCommands}</code></pre><div className="command-actions"><span role="status">{copyState}</span><button className="button secondary small" onClick={()=>void copy()}><Copy size={14}/>Copy commands</button></div></div>
      <div className="ml-setup-card"><h3>Train on independently reviewed PRs</h3><ol><li>Scan authorized public Python pull requests.</li><li>Record independent review labels on eligible completed scans.</li><li>Collect at least 30 unique labeled snapshots from 6 repositories; both classes must appear in all data splits.</li><li>Export authorized numeric features, train offline and configure the resulting JSON artifact.</li></ol><p>See the project's README and <code>docs/phase-05-ml-review-priority.md</code> for the export and training commands. Scores remain advisory, not defect probabilities.</p><a className="button secondary small" href="#/scans">Open scans</a></div>
    </div>
  </Card>;
}

export function Models(){
  const query=useQuery<ModelList>("/models"),dataset=useQuery<DatasetSummary>("/ml/dataset/summary");
  return <><Header title="ML Lab" subtitle="Inspect the active model, training data and holdout evaluation." actions={<Refresh onClick={()=>{query.refresh();dataset.refresh();}}/>}/>
    <QueryContent query={dataset}>{value=><DatasetPanel dataset={value}/>}</QueryContent>
    <QueryContent query={query}>{data=>data.status==="ready"&&data.items.length?<ModelExperiment model={data.items[0]}/>:<ModelSetup reason={data.reason}/>}</QueryContent>
  </>;
}
