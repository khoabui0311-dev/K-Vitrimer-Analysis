"""Independent review probes for PR #68. Synthetic data, temporary library. Run from a checkout with its web build:

    OUT=shots python probes.py ftir stalekin figstale race3 race4 ftir2 ftir3 keptkin figdel compat2 heldedit newrace chooser

The REVIEW_SIDE=base setting selects the baseline steps.
"""
import json,os,sys,re
from pathlib import Path
from urllib.request import Request,urlopen
sys.path.insert(0,os.getcwd())
# Set CHROMIUM_PATH to the Chromium executable if Playwright cannot find its own.
from validation import fs02_figure_stability_browser as fs02
from validation.fs01_figure_browser import EX
HEAD=os.environ.get("REVIEW_SIDE","head")=="head"
def say(*a): print(*a,flush=True)
def shot(u,n,full=False): u.p.screenshot(path=fs02.OUT/(n+".png"),full_page=full)
def quick(u): u.p.get_by_role("button",name="Quick Analysis",exact=True).first.click()
def wbtab(u): quick(u); u.p.locator("nav.studio-toolbar").get_by_role("button",name="Workbook").click() if u.p.locator("nav.studio-toolbar").count() else u.b("Workbook").first.click()
def libpick(u):
    if not u.f("Library project").count(): u.p.get_by_role("button",name=re.compile("^Library|Save to library|library",re.I)).first.click()
    u.f("Library project").select_option(index=1); u.f("Library sample").select_option(index=1)
def labels(u,scope): return u.p.locator(scope).locator("[data-status]").evaluate_all("e=>e.map(x=>x.dataset.status+':'+x.title)")


def lib(u):
    if not u.f("Library project").count(): u.b("Library").last.click()
    u.f("Library project").select_option(label="FS-01 references"); u.p.wait_for_timeout(400)
    u.f("Library sample").select_option(label="Polymer A"); u.p.wait_for_timeout(300)
def tool(u,n): u.p.get_by_role("toolbar",name="Workbook actions").get_by_role("button",name=n,exact=True).click()
def back(u): u.b("\u2190 Back to workbook").click()
def drag(u,sel,a,b):
    g=u.p.locator(sel); box=g.locator(".nsewdrag").first.bounding_box()
    x=g.evaluate("(g,xs)=>xs.map(x=>g._fullLayout.xaxis.l2p(x))",[a,b]); y=box["y"]+box["height"]*.45
    u.p.mouse.move(box["x"]+x[0],y);u.p.mouse.down();u.p.mouse.move(box["x"]+x[1],y,steps=12);u.p.mouse.up()
def edit_cell(u,row=5,col="B",val="0.777"):
    c=u.p.locator(".wb-grid td, .workbook table td").nth(60)
    say("  cell labels", u.p.locator(".workbook table input, .workbook table td").count())

def ftir(u,fx):
    """Saved FTIR result, then the sheet is edited: which state does the result claim?"""
    u.p.goto(u.base); u.b("Workbook").first.click()
    u.sheet(EX/"ftir01"/"Before.csv",["Wavenumber","Absorbance"])
    tool(u,"FTIR"); u.p.locator(".ft-work .js-plotly-plot").wait_for(); u.p.wait_for_timeout(500)
    u.b("Integration limits").click(); drag(u,".ft-work .js-plotly-plot",1760,1640)
    u.f("Integration (cm\u207b\u00b9) from").wait_for()
    u.b("Analyze").click(); u.f("FTIR results").wait_for()
    lib(u); u.f("New FTIR specimen").fill("F1"); u.p.get_by_role("button",name="Save revision").click()
    u.p.get_by_text("Saved 1 revision").wait_for()
    say("after save:",u.p.locator(".ft-spectrum small").inner_text())
    before=u.f("FTIR results").inner_text()
    back(u); edit(u,"9.9"); say("sheet status:",u.p.locator(".wb-status, .workbook").filter(has_text="Edited since saved").count()>0)
    tool(u,"FTIR"); u.p.wait_for_timeout(700)
    say("after editing the sheet:",u.p.locator(".ft-spectrum small").inner_text(),"| titles",labels(u,".ft-spectrum"))
    say("numbers unchanged:",u.f("FTIR results").inner_text()==before); shot(u,"ftir-current-after-edit")
def edit(u,v):
    cell=u.p.locator("[aria-label^='Dataset cells'] [role=gridcell], .wb-sheet td, .wb-scroll td, .workbook td").nth(9)
    cell.dblclick(); u.p.wait_for_timeout(150); u.p.keyboard.press("Control+A"); u.p.keyboard.type(v); u.p.keyboard.press("Enter"); u.p.wait_for_timeout(500)

def race(u,fx):
    """An analysis is still running when another technique is chosen from Quick Analysis."""
    held=[]
    u.p.goto(u.base); u.b("Workbook").first.click()
    u.sheet(EX/"th01"/"DSC-Step.csv",["Temperature","Heat flow"])
    tool(u,"DSC"); u.b("Analyze").wait_for(); u.p.wait_for_timeout(1200); 
    u.p.route("**/thermal/analyze",lambda r: held.append(r))
    u.b("Analyze").click(); u.p.wait_for_timeout(300); say("held",len(held),"error",u.p.locator("[role=alert]").all_inner_texts())
    if not HEAD: say("baseline: no technique cards; leaving unmounts"); return
    quick(u); u.p.locator('[data-technique="tga"] .studio-technique').click(); u.p.wait_for_timeout(500)
    say("title now",u.p.locator(".th-work h2, .sr h2").all_inner_texts())
    for r in held: r.continue_()
    u.p.wait_for_timeout(2500)
    say("title after reply",u.p.locator(".sr h2:visible").all_inner_texts()); say("panel:",u.p.locator(".th-panel:visible").all_inner_texts()[0][:700]); shot(u,"race-tga-shows-dsc",True)
    say("alerts",u.p.locator("[role=alert]:visible").all_inner_texts())

def stalekin(u,fx):
    """A saved kinetic result whose fit was superseded in Prepare Data."""
    project,sample,k=fx
    runs=json.loads(urlopen(u.base+"/api/analyses").read()) if 0 else None
    import sqlite3
    ids=k["run_ids"]; d=json.loads(urlopen(u.base+"/api/v2/numeric/relaxation-fits/"+ids[0]).read())
    say({x:d.get(x) for x in("curve_id","revision_id","is_current","dataset_id")})
    r=Request(u.base+"/api/curves/"+d["curve_id"]+"/region",json.dumps({"mode":"keep","start_s":0,"end_s":600}).encode(),{"Content-Type":"application/json","Origin":u.base})
    try: urlopen(r).read()
    except Exception as e: say("edit",e, e.read()[:300])
    say("is_current",json.loads(urlopen(u.base+"/api/v2/numeric/relaxation-fits/"+ids[0]).read())["is_current"])
    u.p.goto(u.base); u.b("Workbook").first.click(); lib(u); u.b("Stress relaxation").last.click(); u.p.wait_for_timeout(800)
    s=u.p.locator("select:has(option:text('Arrhenius series'))"); say("series selects",s.count())
    s.first.select_option(value=k["id"]); u.p.wait_for_timeout(2000)
    say("kinetics panel:",[x[:260] for x in u.p.locator(".sr-detail:visible").all_inner_texts()]); say(labels(u,".sr-detail")); say("warnings",u.p.locator(".warning:visible,.sr-warn:visible").all_inner_texts()); shot(u,"kinetic-current-with-stale-fit",True)
    u.p.get_by_role("button",name=re.compile("Fit & Overlay")).last.click(); u.p.wait_for_timeout(600); say("fit rows:",u.p.locator("tbody tr:visible").all_inner_texts()[:5]); shot(u,"fit-rows",True)

def compat(u,fx):
    u.p.goto(u.base); u.b("DMA & Tensile").first.click(); s=u.p.frame_locator('iframe[title="DMA and Tensile Studio"]')
    s.get_by_role("tab",name="Protocols",exact=True).click(); s.locator("#protoDemo").click(); s.get_by_text("Protocol datasets (2)").wait_for()
    with u.p.expect_download(): s.locator("#saveBtn").click()
    u.p.wait_for_timeout(400); say("tag after save",s.locator("#compatTag").is_visible())
    u.p.reload(); u.b("DMA & Tensile").first.click(); u.p.wait_for_timeout(900); say("tag after page reload (project still in memory)",s.locator("#compatTag").is_visible())
    s.get_by_role("tab",name="Protocols",exact=True).click(); u.p.wait_for_timeout(500); say("datasets still there",s.get_by_text("Protocol datasets (2)").count())
    with u.p.expect_download(): s.locator("#saveBtn").click()
    u.p.wait_for_timeout(400); s.get_by_role("tab",name="DMA ramp",exact=True).click()
    for n in ("Demo",):
        b=s.get_by_role("button",name=n,exact=True); say("demo buttons",b.count()); b.first.click(); u.p.wait_for_timeout(1500)
    raw=json.loads(u.p.request.get(u.base+"/api/mechanical-studio/api/project").text())
    say("after demo: project has protocols",("protocols" in raw),"tag shown",s.locator("#compatTag").is_visible()); shot(u,"compat-after-demo")

def race2(u,fx):
    """Same race, then save it and send it to a figure: what is recorded?"""
    held=[]
    u.p.goto(u.base); u.b("Workbook").first.click(); u.sheet(EX/"th01"/"DSC-Step.csv",["Temperature","Heat flow"]); lib(u)
    tool(u,"DSC"); u.b("Analyze").wait_for(); u.p.wait_for_timeout(1200)
    u.p.route("**/thermal/analyze",lambda r: held.append(r)); u.b("Analyze").click(); u.p.wait_for_timeout(300)
    quick(u); u.p.locator('[data-technique="tga"] .studio-technique').click(); u.p.wait_for_timeout(400)
    for r in held: r.continue_()
    u.p.wait_for_timeout(1500); say("heading",u.p.locator(".sr h2:visible").all_inner_texts())
    u.f("New specimen label").fill("S1"); shot(u,"race",True)
    with u.p.expect_response(lambda r:r.request.method=="POST" and r.url.endswith("/thermal")) as rep: u.b("Save result").click()
    b=rep.value.json(); say("saved",rep.value.status,{k:b.get(k) for k in("technique","method","definition")}); u.p.wait_for_timeout(700)
    say("panel after save",u.p.locator(".th-panel:visible").first.inner_text()[:160]); say("alerts",u.p.locator("[role=alert]:visible").all_inner_texts())

def heldedit(u,fx):
    """Closing DMA keeps the result; editing the sheet must drop it."""
    u.p.goto(u.base); u.b("Workbook").first.click(); u.dma("DMA-A"); u.p.wait_for_timeout(400)
    back(u); tool(u,"DMA"); u.p.wait_for_timeout(600); say("kept result:",u.p.get_by_text("Analysis result").count())
    back(u); edit(u,"500"); tool(u,"DMA"); u.p.wait_for_timeout(900); say("after edit, result shown:",u.p.get_by_text("Analysis result").count())

def newrace(u,fx):
    """New figure is chosen while a save of the current figure is running."""
    held=[]
    u.p.goto(u.base); u.b("Workbook").first.click(); u.dma("DMA-A"); u.send(); u.ready(); u.f("Figure name").fill("Mine")
    u.p.route("**/api/figure-compositions",lambda r: held.append(r) if r.request.method=="POST" else r.continue_())
    u.b("Save new figure").click(); u.p.wait_for_timeout(300); n=u.b("New figure"); say("New figure disabled during save:",n.is_disabled())
    if not n.is_disabled():
        n.click(); u.p.wait_for_timeout(300); say("asked",u.ask().count())
        if u.ask().count(): say("discard disabled",u.ask().get_by_role("button",name="Discard changes").is_disabled())
    for r in held: r.continue_()
    u.p.wait_for_timeout(1200); say("saved figures",[x["name"] for x in u.saved()],"dialog",u.ask().count(),"name",u.f("Figure name").input_value() if u.f("Figure name").count() else None)
    if u.ask().count(): u.ask().get_by_role("button",name="Cancel").click()
    # dirty guard
    u.f("Figure name").fill("Edited"); u.b("New figure").click(); say("dirty asks",u.ask().count()); u.p.keyboard.press("Escape"); u.p.wait_for_timeout(200); say("kept after Escape",u.f("Figure name").input_value())
    # leave and come back, legacy page and back
    u.b("Legacy publication figures").click(); u.p.wait_for_timeout(300); u.b("Figure Studio").first.click(); u.p.wait_for_timeout(300); say("draft after visits",u.f("Figure name").input_value())
    u.b("New figure").click(); u.ask().get_by_role("button",name="Discard changes").click(); u.p.get_by_role("region",name="Start a figure").wait_for()
    u.f("Open a saved figure").select_option(label=None,index=1); u.p.wait_for_timeout(1500); say("reopened",u.f("Figure name").input_value(),labels(u,".fs-status"))
    # composer computed layout: New figure while a computed save runs
    u.b("New figure").click(); u.p.wait_for_timeout(300); say("clean: asked",u.ask().count(),"start shown",u.p.get_by_role("region",name="Start a figure").count())

def newrace2(u,fx):
    """Saved-analyses layout: a clean saved figure, a slow preview, then New figure."""
    held=[]; p=u.p
    p.goto(u.base); u.b("Figure Studio").first.click(); p.wait_for_timeout(1200)
    p.locator(".composer-source input[type=checkbox]").first.check(); u.b("Remove").last.click(); p.wait_for_timeout(200); u.f("Figure project name").fill("Comp"); p.wait_for_timeout(300)
    b=u.b("Save new figure project"); say("save disabled",b.is_disabled())
    p.route("**/api/figure-compositions",lambda r: held.append(r) if r.request.method=="POST" else r.continue_()); b.click(); p.wait_for_timeout(300)
    u.b("New figure").click(); p.wait_for_timeout(200); say("during save asked",u.ask().count(),[(x.inner_text(),x.is_disabled()) for x in u.ask().get_by_role("button").all()])
    for r in held: r.continue_()
    p.wait_for_timeout(1500); say("dialog",u.ask().count(),"saved",[x["name"] for x in u.saved()])
    if u.ask().count(): u.ask().get_by_role("button",name="Cancel").click()
    say("status",labels(u,".card-head")); pend=[]
    p.route("**/figure-compositions/preview*",lambda r: pend.append(r)); p.route("**/preview*",lambda r: pend.append(r)); u.b("Preview composition").click(); p.wait_for_timeout(400); say("pending previews",[r.request.url[-50:] for r in pend])
    u.b("New figure").click(); p.wait_for_timeout(300); say("start shown",p.get_by_role("region",name="Start a figure").count(),"name",repr(u.f("Figure project name").input_value()))
    for r in pend: r.continue_()
    p.wait_for_timeout(4000); say("after late preview: start shown",p.get_by_role("region",name="Start a figure").count(),"status",labels(u,".card-head"),"images",p.locator("img:visible").count(),"warnings",p.locator(".warning:visible").all_inner_texts()); shot(u,"late-preview",True)

def figstale(u,fx):
    """Prepare Data (UI) supersedes a fit; how do the saved figure and the kinetics label themselves?"""
    p=u.p; ids=fx[2]["run_ids"]
    p.goto(u.base); u.b("Figure Studio").first.click(); p.wait_for_timeout(1000); p.locator(".composer-source input[type=checkbox]").first.check(); u.b("Remove").last.click(); u.f("Figure project name").fill("Comp"); u.b("Save new figure project").click(); p.wait_for_timeout(1200); say("saved",labels(u,".card-head"))
    d=json.loads(urlopen(u.base+"/api/v2/numeric/relaxation-fits/"+ids[0]).read())
    curves=[json.loads(urlopen(u.base+"/api/v2/numeric/relaxation-fits/"+i).read())["curve_id"] for i in ids]
    for c in curves: urlopen(Request(u.base+"/api/curves/"+c+"/region",json.dumps({"mode":"keep","start_s":0,"end_s":600}).encode(),{"Content-Type":"application/json","Origin":u.base})).read()
    p.reload(); u.b("Figure Studio").first.click(); p.wait_for_timeout(800); u.f("Open a saved figure").select_option(index=1); p.wait_for_timeout(1200)
    say("reopened, sources superseded",labels(u,".card-head"),p.locator(".card-head:visible").first.inner_text()); shot(u,"figure-current-and-stale")

def natural(u,fx):
    """No interception: how long is the window of the race on a large sheet?"""
    import time
    n=20000; f=fs02.OUT/"DSC-Large.csv"
    f.write_text("Temperature,Heat flow\n\u00b0C,mW\n"+"".join(f"{20+120*i/n:.4f},{1+max(0,min(1,(20+120*i/n-70)/20)):.5f}\n" for i in range(n)),encoding="utf-8")
    u.p.goto(u.base); u.b("Workbook").first.click(); u.sheet(f,["Temperature","Heat flow"]); tool(u,"DSC"); u.b("Analyze").wait_for(); u.p.wait_for_function("()=>{const b=[...document.querySelectorAll('button')].find(b=>b.innerText==='Analyze');return b&&!b.disabled}"); u.p.wait_for_timeout(500)
    t0=time.time(); d=[]; u.p.on("response",lambda r: d.append(round(time.time()-t0,2)) if r.url.endswith("/thermal/analyze") else None)
    u.b("Analyze").click(); quick(u); u.p.locator('[data-technique="tga"] .studio-technique').click(); say("clicked after",round(time.time()-t0,2)); u.p.wait_for_timeout(4000)
    say("reply after",d,"heading",u.p.locator(".sr h2:visible").all_inner_texts(),"| Tg shown",u.p.get_by_text("Tg midpoint").count())

def scopes(u,fx):
    """Quick sheets survive a visit to a sample workbook and a reload; unsaved data warns."""
    p=u.p; p.goto(u.base); u.b("Workbook").first.click(); u.sheet(EX/"th01"/"DMA-A.csv",[]); p.wait_for_timeout(500)
    u.b("Research Workspace").first.click(); p.wait_for_timeout(500)
    say("side",p.locator("aside").inner_text()[:300])
    p.locator("aside select").first.select_option(label="FS-01 references"); p.wait_for_timeout(700); say("tree",p.locator("aside").inner_text()[:400])
    p.locator("aside").get_by_text("Unassigned (legacy").last.click(); p.wait_for_timeout(300)
    if p.locator("aside").get_by_text("Polymer A").count(): p.locator("aside").get_by_text("Polymer A").last.click(); p.wait_for_timeout(500)
    nav=p.locator("nav.studio-toolbar"); nav.get_by_role("button",name="Workbook").click(); p.wait_for_timeout(700)
    say("sample workbook",p.locator("section.workbook:visible").get_attribute("data-context"),p.get_by_role("tab",name="DMA-A").count())
    wbtab(u); p.wait_for_timeout(500); say("quick",p.locator("section.workbook:visible").get_attribute("data-context"),p.get_by_role("tab",name="DMA-A").count())
    u.dialogs.clear(); p.reload(); p.wait_for_timeout(800); say("reload dialogs",u.dialogs); u.b("Workbook").first.click(); say("after reload",p.get_by_role("tab",name="DMA-A").count())

def scale(u,fx):
    """Real layout at 1366x768 and 1920x1080, 100/125/150 % equivalent. Reports sideways scroll and clipped controls."""
    JS="""()=>{const w=document.documentElement.clientWidth,bad=[];for(const e of document.querySelectorAll('button,select,input,a,h1,h2,p')){
      if(!e.checkVisibility||!e.checkVisibility())continue;const r=e.getBoundingClientRect();if(!r.width||e.type==='file')continue;
      let q=e.parentElement,scroll=false;while(q){const o=getComputedStyle(q).overflowX;if(o==='auto'||o==='scroll')scroll=true;q=q.parentElement}
      if(!scroll&&(r.right>w+1||r.left<-1))bad.push('off '+(e.innerText||e.ariaLabel||'').slice(0,40));
      if(e.tagName==='BUTTON'&&(e.scrollWidth>e.clientWidth+2||e.scrollHeight>e.clientHeight+3)&&getComputedStyle(e).overflow!=='visible')bad.push('clip '+(e.innerText||'').slice(0,40));}
      return [document.documentElement.scrollWidth-w,[...new Set(bad)].slice(0,8)]}"""
    p=u.p; b=p.context.browser
    for W,H in((1366,768),(1920,1080)):
        for z in(1,1.25,1.5):
            c=b.new_context(viewport={"width":round(W/z),"height":round(H/z)},device_scale_factor=z); q=c.new_page(); q.set_default_timeout(8000); q.goto(u.base); q.wait_for_timeout(500)
            v=type(u)(q,u.base); out={}
            def rec(n): q.evaluate("scrollTo(0,0)"); out[n]=q.evaluate(JS); q.screenshot(path=fs02.OUT/f"{W}-{int(z*100)}-{n}.png")
            rec("quick"); q.get_by_text("Where is my work saved?").click(); q.wait_for_timeout(200)
            d=q.locator("dialog.scope-dialog").evaluate("e=>[e.getBoundingClientRect().height,innerHeight,e.scrollHeight>e.clientHeight,getComputedStyle(e).overflowY,document.activeElement.innerText]"); out["dialogbox"]=d; rec("scopes"); q.keyboard.press("Escape")
            q.locator('[data-technique="dsc"] .studio-technique').click(); q.wait_for_timeout(300); rec("guide")
            v.sheet(EX/"th01"/"DMA-A.csv",fs02.DMA); rec("sheet"); v.p.get_by_role("toolbar",name="Workbook actions").get_by_role("button",name="DMA",exact=True).click(); q.wait_for_timeout(900); rec("dma")
            v.b("Figure Studio").first.click(); q.wait_for_timeout(500); rec("composer"); v.b("Quick Analysis").click(); q.locator('[data-technique="tensile"] .studio-technique').click(); q.wait_for_timeout(1000); rec("studio")
            say(W,z,json.dumps(out)); say("errors",v.errors) if v.errors else None; c.close()

def analyzed_ftir(u,saved):
    u.p.goto(u.base); u.b("Workbook").first.click(); u.sheet(EX/"ftir01"/"Before.csv",["Wavenumber","Absorbance"])
    tool(u,"FTIR"); u.p.locator(".ft-work .js-plotly-plot").wait_for(); u.p.wait_for_timeout(500)
    u.b("Integration limits").click(); drag(u,".ft-work .js-plotly-plot",1760,1640); u.b("Analyze").click(); u.f("FTIR results").wait_for(); lib(u)
    u.f("New FTIR specimen").fill("F1")
    if saved: u.b("Save revision").click(); u.p.get_by_text("Saved 1 revision").wait_for()
def fl(u): return u.p.locator(".ft-spectrum").inner_text().replace("\n"," | ")
def ftir2(u,fx):
    analyzed_ftir(u,False); say("unsaved:",fl(u)); back(u); edit(u,"9.9"); tool(u,"FTIR"); u.p.wait_for_timeout(500); say("unsaved, edited:",fl(u))
    if not u.f("New FTIR specimen").input_value(): u.f("New FTIR specimen").fill("F1")
    u.b("Save revision").click(); u.p.wait_for_timeout(1500); say("save of stale result: alerts",u.p.locator("[role=alert]:visible").all_inner_texts(),"|",fl(u))
    u.b("Edit selections").click(); u.p.wait_for_timeout(700); u.b("Analyze").click(); u.f("FTIR results").wait_for(); say("analyzed again:",fl(u))
    say("new numbers",u.f("FTIR results").inner_text()[:120].replace("\n"," "))
def ftir3(u,fx):
    analyzed_ftir(u,True); back(u)
    t=u.p.locator(".workbook input").evaluate_all("e=>e.map(x=>x.getAttribute('aria-label')).filter(Boolean).slice(0,6)"); say(t)
    u.p.get_by_label(re.compile("^Dataset (title|name)$|^Title$",re.I)).first.fill("Renamed"); u.p.wait_for_timeout(300); tool(u,"FTIR"); u.p.wait_for_timeout(400); say("only renamed:",fl(u))

def dsc_held(u,fail=False):
    held=[]; u.p.goto(u.base); u.b("Workbook").first.click(); u.sheet(EX/"th01"/"DSC-Step.csv",["Temperature","Heat flow"]); lib(u)
    tool(u,"DSC"); u.b("Analyze").wait_for(); u.p.wait_for_timeout(1200); u.p.route("**/thermal/analyze",lambda r: held.append(r)); u.b("Analyze").click(); u.p.wait_for_timeout(300); return held
def pick(u,n): quick(u); u.p.locator(f'[data-technique="{n}"] .studio-technique').click(); u.p.wait_for_timeout(400)
def h2(u): return u.p.locator(".sr h2:visible").all_inner_texts()
def st(u): return [x for x in u.p.locator("[role=status]:visible,[role=alert]:visible").all_inner_texts()]
def race3(u,fx):
    held=dsc_held(u); pick(u,"tga"); say("waiting:",h2(u),st(u)); held.pop().continue_(); u.p.wait_for_timeout(1500); say("after reply:",h2(u),"Tg",u.p.get_by_text("Tg midpoint").count(),st(u))
    back(u); tool(u,"DSC"); u.p.wait_for_timeout(900); say("DSC reopened: result kept",u.p.get_by_text("Tg midpoint").count())
    # last choice wins; card of the running tool keeps its result
    u.b("Analyze").click(); u.p.wait_for_timeout(300); pick(u,"tga"); pick(u,"rheology"); say(st(u)); pick(u,"dsc"); say("same tool chosen last:",st(u)); held.pop().continue_(); u.p.wait_for_timeout(1500); say("after:",h2(u),"Tg",u.p.get_by_text("Tg midpoint").count())
def race4(u,fx):
    held=dsc_held(u); pick(u,"plot"); held.pop().abort(); u.p.wait_for_timeout(1200); say("failed analysis, plot chosen:",st(u),"plot builder",u.p.locator(".pb").count())
    back(u); tool(u,"DSC"); u.p.wait_for_timeout(1200); u.b("Analyze").click(); u.p.wait_for_timeout(300)
    quick(u); u.p.wait_for_timeout(200); held.pop().continue_(); u.p.wait_for_timeout(1000); u.b("Workbook").first.click(); say("nothing chosen, returned:",h2(u),"Tg",u.p.get_by_text("Tg midpoint").count())
    # a choice made while a save runs
    u.p.route("**/thermal",lambda r: held.append(r) if r.request.method=="POST" else r.continue_()); u.f("New specimen label").fill("S1"); u.b("Save result").click(); u.p.wait_for_timeout(700); pick(u,"tga"); say("during save:",h2(u),st(u),"held",len(held)); held.pop().continue_(); u.p.wait_for_timeout(1500); say("after save:",h2(u)); 
    items=json.loads(urlopen(u.base+"/api/v2/numeric/samples/"+fx[1]+"/thermal").read()); say("library",[(x["technique"],x["specimen"]) for x in items])

def region(u,run,path,body):
    c=json.loads(urlopen(u.base+"/api/v2/numeric/relaxation-fits/"+run).read())["curve_id"]
    urlopen(Request(u.base+"/api/curves/"+c+"/"+path,json.dumps(body).encode(),{"Content-Type":"application/json","Origin":u.base})).read()
def keptkin(u,fx):
    k=fx[2]; r=k["run_ids"][0]; p=u.p; p.goto(u.base); u.b("Workbook").first.click(); lib(u); tool(u,"Stress relaxation"); p.wait_for_timeout(700); u.f("Saved kinetics").select_option(k["id"]); p.wait_for_timeout(1500)
    s=lambda: [x.split(":")[0] for x in labels(u,".sr-detail")]; ea=p.locator(".sr-stats").inner_text(); rows=lambda:[x.split(":")[0] for x in labels(u,"tbody")]
    say("open:",s(),rows()); quick(u); region(u,r,"region",{"mode":"keep","start_s":0,"end_s":600}); wbtab(u); p.wait_for_timeout(1200); say("superseded elsewhere:",s(),rows(),"Ea same",p.locator(".sr-stats").inner_text()==ea)
    quick(u); region(u,r,"undo",{}); wbtab(u); p.wait_for_timeout(1200); say("undone elsewhere:",s(),rows(),"Ea same",p.locator(".sr-stats").inner_text()==ea)

def figdel(u,fx):
    p=u.p; p.goto(u.base); u.b("Figure Studio").first.click(); p.wait_for_timeout(1000); p.locator(".composer-source input[type=checkbox]").first.check(); u.b("Remove").last.click(); u.f("Figure project name").fill("Comp"); u.b("Save new figure project").click(); p.wait_for_timeout(1200); lab=lambda:[x.split(":")[0] for x in labels(u,".card-head")]
    say("saved:",lab()); u.f("Figure project name").fill("Comp 2"); quick(u); region(u,fx[2]["run_ids"][0],"region",{"mode":"keep","start_s":0,"end_s":600}); u.b("Figure Studio").first.click(); p.wait_for_timeout(1000); say("unsaved edit + superseded:",lab(),"draft name kept",u.f("Figure project name").input_value())
    p.get_by_text("Manage saved figures").click(); p.wait_for_timeout(300); d=p.get_by_role("button",name=re.compile("Delete|Remove figure",re.I)); say("delete buttons",d.count()); d.first.click(); p.wait_for_timeout(900)
    c=p.get_by_role("dialog").get_by_role("button",name=re.compile("Delete",re.I))
    if c.count(): c.first.click(); p.wait_for_timeout(800)
    quick(u); u.b("Figure Studio").first.click(); p.wait_for_timeout(1000); say("deleted figure, return: alerts",p.locator("[role=alert]:visible").all_inner_texts(),lab(),u.f("Figure project name").input_value(),"in list",[x["name"] for x in u.saved()])

def compat2(u,fx):
    p=u.p; s=p.frame_locator('iframe[title="DMA and Tensile Studio"]'); go=lambda:(u.b("DMA & Tensile").first.click(),p.wait_for_timeout(1300)); tag=lambda:s.locator("#compatTag").is_visible()
    p.goto(u.base); go(); say("empty:",tag()); s.get_by_role("tab",name="Protocols",exact=True).click(); s.locator("#protoDemo").click(); s.get_by_text("Protocol datasets (2)").wait_for(); say("2.1 part added, not saved:",tag())
    p.reload(); go(); say("reload:",tag()); s.locator("#newBtn").click(); s.get_by_role("button",name="New project").click(); p.wait_for_timeout(700); say("New:",tag()); p.reload(); go(); say("New + reload:",tag())
    s.locator("#openFile").set_input_files("tests/fixtures/tensile_v45_demo.vdma"); p.wait_for_timeout(2500); say("2.0 file:",tag()); p.reload(); go(); say("2.0 file + reload:",tag(),"|",s.locator("#status").inner_text())

def chooser(u,fx):
    """Enter on Open CSV / Excel, many times: does the app always ask the browser for a file?"""
    p=u.p; early=[]
    for mode in("late","early"):
        ok=clicks=0
        if mode=="early": p.on("filechooser",lambda c: early.append(1))
        for n in range(12):
            p.goto(u.base); u.b("Workbook").first.click(); b=u.b("Open CSV / Excel\u2026"); b.wait_for(); p.wait_for_timeout(120)
            p.evaluate("()=>{window.__c=[];const i=document.querySelector('input[type=file][aria-label=\"Open data file\"]');i.addEventListener('click',e=>window.__c.push([e.defaultPrevented,navigator.userActivation.isActive]))}")
            b.focus()
            if mode=="late":
                try:
                    with p.expect_file_chooser(timeout=1500): p.keyboard.press("Enter")
                    ok+=1
                except Exception: pass
            else:
                k=len(early); p.keyboard.press("Enter"); p.wait_for_timeout(500); ok+=len(early)>k
            c=p.evaluate("window.__c"); clicks+=len(c)==1 and c[0]==[False,True]
        say(mode,"listener: chooser seen",ok,"of 12; file input activated by the key",clicks,"of 12")
for n,f in list(globals().items()):
    if callable(f) and getattr(f,"__module__",0)=="__main__": setattr(fs02,"p_"+n,f)
if __name__=="__main__":
    for n in sys.argv[1:]:
        fs02.PORTS["p_"+n]=8000; fs02.run("p_"+n)
