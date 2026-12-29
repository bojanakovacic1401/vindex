import { chromium } from "playwright";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const web = path.resolve(fileURLToPath(new URL("..", import.meta.url)));
const root = path.resolve(web, "../..");
const python = process.env.VINDEX_TEST_PYTHON || path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const apiPort = Number(process.env.VINDEX_TEST_API_PORT || 18763);
const webPort = Number(process.env.VINDEX_TEST_WEB_PORT || 5176);
const frontUrl = "http://127.0.0.1:" + webPort;
const backendUrl = "http://127.0.0.1:" + apiPort;
const output = path.join(web, "test-results");
const children = [];
const fixtureToken = randomUUID();
let browser;

function start(command, args, cwd, env = process.env) {
  const child = spawn(command, args, { cwd, env, stdio: ["ignore", "inherit", "inherit"] });
  children.push(child);
  child.on("error", err => console.error("Child process failed", err.message));
  return child;
}
async function assertPortFree(port) {
  await new Promise((resolve,reject)=>{
    const socket=createServer();
    socket.once("error",()=>reject(new Error("Browser test port "+port+" is already in use")));
    socket.listen(port,"127.0.0.1",()=>socket.close(resolve));
  });
}
async function waitFor(url, child, token = null) {
  for (let i = 0; i < 100; i++) {
    if (child.exitCode !== null) throw new Error("Test server exited before startup.");
    try { const response=await fetch(url, { signal: AbortSignal.timeout(1500) }); if (response.ok && (!token || (await response.json()).fixture_token===token)) return; } catch {}
    await new Promise(resolve => setTimeout(resolve, 300));
  }
  throw new Error("Test server did not become ready: " + url);
}
async function click(page, name) { await page.getByRole("button", { name, exact: true }).click(); }
async function visible(locator) { await locator.waitFor({ state: "visible", timeout: 20000 }); }
try {
  if (!existsSync(python) && !process.env.VINDEX_TEST_PYTHON) throw new Error("Set VINDEX_TEST_PYTHON to the prepared project Python interpreter.");
  await mkdir(output, { recursive: true });
  await assertPortFree(apiPort); await assertPortFree(webPort);
  const backend = start(python, ["apps/api/tests/web_fixture_server.py", "--port", String(apiPort), "--token", fixtureToken], root);
  await waitFor(backendUrl + "/fixture-health", backend, fixtureToken);
  const frontend = start(process.execPath, ["node_modules/vite/bin/vite.js", "--port", String(webPort)], web, {
    ...process.env, VINDEX_API_TARGET: backendUrl,
  });
  await waitFor(frontUrl, frontend);
  browser = await chromium.launch({ headless: true, ...(process.env.VINDEX_TEST_CHROMIUM ? { executablePath: process.env.VINDEX_TEST_CHROMIUM } : {}), args: ["--no-sandbox"] });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));

  await page.goto(frontUrl);
  await visible(page.getByRole("heading",{name:"Workspace access"}));
  await page.getByLabel("Access key").fill("incorrect-fixture-key");
  await click(page,"Unlock workspace");
  await visible(page.getByText("Access key is incorrect.",{exact:true}));
  await page.getByLabel("Access key").fill("browser-fixture-only-key-0123456789abcdef");
  await click(page,"Unlock workspace");
  await visible(page.getByText("Isolated demo",{exact:true}));
  await visible(page.getByText("Completed scans", { exact: true }));
  await visible(page.getByText("Model available", { exact: true }));
  assert.match(await page.locator(".stat").first().innerText(), /3/);
  assert.equal(await page.getByText("Local services",{exact:true}).count(),0);
  assert.equal(await page.getByText("Demo services",{exact:true}).count(),0);
  const recent=await page.locator(".recent-panel").boundingBox();
  const model=await page.locator(".model-panel").boundingBox();
  const severity=await page.locator(".severity-panel").boundingBox();
  assert.ok(Math.abs(recent.y-model.y)<=1 && Math.abs(recent.height-model.height)<=1,"Overview lower cards must align vertically");
  assert.ok(Math.abs(severity.x-model.x)<=1 && Math.abs(severity.width-model.width)<=1,"Overview columns must align across both rows");
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({ path: path.join(output, "overview-desktop.png"), fullPage: true });

  // Route/API error state verified with an invalid public URL in the fixture.
  await page.getByRole("link", { name: "Repositories", exact: true }).click();
  await page.getByLabel("Public GitHub repository URL").fill("https://github.com/nonfixture/not-found");
  await click(page,"Connect repository");
  await visible(page.getByRole("alert"));
  await page.getByLabel("Public GitHub repository URL").fill("https://github.com/vindex-fixtures/browser-test");
  await click(page,"Connect repository");
  await visible(page.getByRole("heading",{name:"vindex-fixtures/browser-test",exact:true}));
  await click(page,"Sync pull requests");
  await visible(page.getByText("Improve request validation and error handling",{exact:true}));
  const prRow=page.getByRole("row").filter({hasText:"Improve request validation and error handling"});
  await prRow.getByRole("button",{name:"Run scan"}).click();
  await visible(page.getByRole("heading",{name:"PR #24 review",exact:true}));
  await visible(page.getByText("Advisory risk score",{exact:true}));
  const scanRoute=await page.evaluate(()=>location.hash);
  await visible(page.getByText("Synthetic demo model.",{exact:true}));
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({path:path.join(output,"scan-desktop.png"),fullPage:true});

  await page.getByLabel("Review judgment").selectOption("review_advised");
  await page.getByLabel("I independently reviewed the PR",{exact:false}).check();
  await click(page,"Save label");
  await visible(page.getByText("Manual label saved.",{exact:true}));

  const downloadEvent=page.waitForEvent("download");
  await click(page,"JSON report");
  const download=await downloadEvent;
  assert.match(download.suggestedFilename(),/^vindex-scan-.*\.json$/);
  await download.saveAs(path.join(output,"report.json"));
  const report=await import("node:fs/promises").then(fs=>fs.readFile(path.join(output,"report.json"),"utf8")).then(JSON.parse);
  assert.equal(report.risk.is_demo,true);
  assert.equal(report.manual_label.label,"review_advised");

  await page.getByRole("link",{name:"Open findings explorer",exact:true}).click();
  await visible(page.getByRole("heading",{name:"Findings explorer",exact:true}));
  await visible(page.getByText("Evidence reference",{exact:true}));
  await page.getByRole("combobox",{name:"Severity",exact:true}).selectOption("medium");
  await visible(page.getByRole("heading",{name:/error handling/i,exact:true}));
  await click(page,"Explain finding");
  await visible(page.getByRole("heading",{name:"Suggested verification test"}));
  await visible(page.getByRole("heading",{name:"Retrieved evidence"}));
  await page.getByLabel("Review status").selectOption("accepted");
  await page.getByLabel("Review note").fill("Fixture review decision");
  await click(page,"Save review decision");
  await visible(page.getByText("Fixture review decision",{exact:true}));
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({path:path.join(output,"findings-desktop.png"),fullPage:true});
  await page.getByRole("link",{name:"Analytics",exact:true}).click();
  await page.getByLabel("Repository",{exact:true}).selectOption({label:"vindex-fixtures/browser-test"});
  await visible(page.getByText("Reviewed PRs",{exact:true}));
  await page.getByLabel("Repository",{exact:true}).selectOption({label:"vindex-fixtures/atlas-api"});
  const before=page.getByLabel("Before scan");
  await visible(before);
  // The seeded atlas PR has two configurations of the same snapshot.
  const options=await before.locator("option").evaluateAll(items=>items.filter(x=>x.value).map(x=>x.value));
  let matched=false;
  for(const id of options){
    await before.selectOption(id);
    const matches=await page.getByLabel("After scan").locator("option").evaluateAll(items=>items.filter(x=>x.value).map(x=>x.value));
    if(matches.length){await page.getByLabel("After scan").selectOption(matches[0]);matched=true;break;}
  }
  assert.equal(matched,true,"Expected a pair of same-PR scan snapshots");
  await click(page,"Compare scans");
  await visible(page.getByText("Count delta",{exact:true}));
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({path:path.join(output,"analytics-desktop.png"),fullPage:true});

  await page.getByRole("link",{name:"ML Lab",exact:true}).click();
  await visible(page.getByRole("heading",{name:"Confusion matrix",exact:true}));
  await visible(page.getByText("Synthetic demo experiment.",{exact:true}));
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({path:path.join(output,"ml-lab-desktop.png"),fullPage:true});

  // Explicitly simulate the API's supported missing-model response; do not
  // replace the actual scan/database fixture. Verify it isn't shown as a scan failure.
  const missingRisk="**/api/v1/scans/*/risk";
  const missingModels="**/api/v1/models";
  await page.route(missingRisk,route=>route.fulfill({status:503,json:{error:{code:"model_unavailable",message:"No configured trained model artifact. Train or select one locally."}}}));
  await page.route(missingModels,route=>route.fulfill({status:200,json:{status:"unavailable",reason:"model_unavailable",items:[]}}));
  await page.evaluate(hash=>{location.hash=hash;},scanRoute);
  await visible(page.getByText("Your scan is complete.",{exact:false}));
  await visible(page.getByRole("heading",{name:"Scan lifecycle"}));
  await page.getByRole("link",{name:"Set up ML model",exact:true}).click();
  await visible(page.getByRole("heading",{name:"Train on independently reviewed PRs"}));
  await visible(page.getByRole("heading",{name:"Try the synthetic demo"}));
  await visible(page.getByRole("button",{name:"Copy commands"}));
  assert.match(await page.locator(".ml-setup-card pre").innerText(),/RAG_ENABLE_OLLAMA = "false"/);
  await page.unroute(missingRisk);
  await page.unroute(missingModels);

  await page.setViewportSize({width:390,height:844});
  await click(page,"Open navigation");
  await page.getByRole("link",{name:"Overview",exact:true}).click();
  await visible(page.getByRole("heading",{name:"Overview",exact:true}));
  await visible(page.getByText("Completed scans",{exact:true}));
  await page.locator(".sidebar.mobile-open").waitFor({state:"detached"});
  await page.evaluate(()=>window.scrollTo({top:0,left:0,behavior:"instant"}));
  await page.screenshot({path:path.join(output,"overview-mobile.png"),fullPage:true});
  const mobileLayout=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,overflow:[...document.querySelectorAll("*")].map(e=>({tag:e.tagName,cls:typeof e.className==="string"?e.className:"svg",right:e.getBoundingClientRect().right,width:e.getBoundingClientRect().width})).filter(r=>r.right>innerWidth+2&&r.width>0).slice(0,20)}));
  if(mobileLayout.scroll>mobileLayout.width)console.log("Mobile overflow",JSON.stringify(mobileLayout));
  assert.equal(mobileLayout.scroll<=mobileLayout.width,true,"Mobile page overflows");
  await page.setViewportSize({width:1440,height:1000});
  await click(page,"Lock workspace");
  await visible(page.getByRole("heading",{name:"Workspace access"}));
  assert.deepEqual(pageErrors,[]);
  console.log("PASS: actual FastAPI + isolated SQLite, simulated GitHub/queue: import, sync, scan, risk, labels, download, findings, explanations, review decisions, analytics, same-PR comparison, access gate, aligned dashboard, missing model UI, ML Lab, mobile.");
} finally {
  await browser?.close();
  for (const child of children.reverse()) child.kill();
}
