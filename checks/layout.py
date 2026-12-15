"""Responsive and accessibility smoke tests. Use NEX_AXE_JS for optional axe-core checks."""

import json
import os
from pathlib import Path

from .session import OUTPUT, running

ROUTES = {
    "home": "#setup",
    "academy": "#curriculum",
    "academy&id=castle": "#board",
    "puzzles": "#tasks",
    "puzzles&id=daily": "#board",
    "analysis": "#import-game",
    "tournaments": "[data-events=now]",
    "live": "#app .empty",
    "history": "select[name=pool]",
    "leaders": "[data-scope=global]",
    "friends": "#friend-tabs",
    "profile": "#medals",
}
SIZES=[(320,568),(360,640),(390,844),(430,932),(667,375),(768,1024),
       (920,690),(921,740),(1024,768),(1280,720),(1440,900),(1920,1080)]

BOARD = """
() => {
 const b=document.querySelector(".board");
 const grid=[...document.querySelectorAll(".board .sq")];
 if(!b)return null;
 const rect=b.getBoundingClientRect();
 const cells=grid.map(e=>e.getBoundingClientRect());
 const men=[...document.querySelectorAll(".board .man")].map(e=>e.getBoundingClientRect());
 const outside=men.filter(e=>e.left<rect.left-0.1||e.top<rect.top-0.1||
           e.right>rect.right+0.1||e.bottom>rect.bottom+0.1);
 const equal=cells.every(e=>Math.abs(e.width-e.height)<.1&&Math.abs(e.width-rect.width/8)<.1);
 const distinct=new Set(grid.map(e=>e.dataset.square)).size;
 return {count:grid.length,unique:distinct,men:men.length,outside:outside.length,
         equal,width:rect.width,height:rect.height};
}"""


def board_ok(page,count=None):
    grid=page.evaluate(BOARD)
    assert grid and grid["count"]==grid["unique"]==64,grid
    assert grid["outside"]==0 and grid["equal"] and grid["width"]>100 and abs(grid["width"]-grid["height"])<.1,grid
    if count is not None:
        assert grid["men"]==count,grid
    return grid


def overflow(page):
    return page.evaluate("""() => {
      const w=document.documentElement.clientWidth;
      const bad=[...document.querySelectorAll('main button, main input, #dock button, main .paper, main select,main label,main .board, .segments button')].filter(e=>{
       const r=e.getBoundingClientRect();
       return r.width&&r.height&&(r.right>w+1||r.left<-1||e.scrollWidth>e.clientWidth+3&&!e.matches('input,select,.sq,.paper'));
      });
      return {width:w,scroll:document.body.scrollWidth, overflow:bad.map(e=>[e.className,e.tagName,e.textContent.slice(0,30),e.scrollWidth,e.clientWidth]).slice(0,5)};
    }""")


def axe_results(page):
    if not os.getenv("NEX_AXE_JS"):
        return []
    if not page.evaluate("!!window.axe"):
        page.add_script_tag(path=Path(os.environ["NEX_AXE_JS"]))
    return page.evaluate("""async ()=>(await axe.run(document,{
     runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']}})).violations.map(v=>({
      id:v.id,impact:v.impact,count:v.nodes.length,
      example:v.nodes.slice(0,3).map(n=>[n.target,n.failureSummary])}))""")


def layout(session):
    issues=[]
    axe={}
    for light in (False,True):
        theme="light" if light else "dark"
        page=session.page(width=390,height=844,touch=True,reduced_motion=True)
        if light:
            page.locator('#phone [data-act=settings]').click()
            page.locator('[data-value=light]').click()
            page.locator('#dialog [data-act=close]').click()
        sizes=SIZES if not light else [(390,844),(1280,720)]
        for key,anchor in ROUTES.items():
            if key!="home":page.goto("/?page="+key,wait_until="domcontentloaded")
            page.locator("#app "+anchor if not anchor.startswith("#app ") else anchor).first.wait_for()
            page.evaluate("document.fonts.ready")
            assert page.locator("html").get_attribute("data-theme")==theme
            for w,h in sizes:
                page.set_viewport_size({"width":w,"height":h})
                page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(r))))")
                info=overflow(page)
                name=f"{key.replace('&id=','-')}-{w}-{theme}"
                if info["scroll"]>w or info["overflow"]:
                    issues.append((name,"overflow",info))
                if key=="home" or "&id=" in key:
                    try:
                        board_ok(page,32 if key=="home" else None)
                    except AssertionError as ex:
                        issues.append((name,"board",str(ex)))
                    if key=="home":
                        fits=page.locator(".start").evaluate("""el=>{let r=el.getBoundingClientRect();
                        return document.elementFromPoint(r.left+r.width/2,r.bottom-3)?.closest('button')===el}""")
                        if not fits:issues.append((name,"CTA hidden"))
                if w in (320,390,1280) or issues and issues[-1][0]==name:
                    page.screenshot(path=OUTPUT/(name+".png"))
                if w in (390,1280):
                    violations=axe_results(page)
                    if violations:axe[name]=violations
            print("✓",key,theme,len(sizes),"sizes",flush=True)
        page.context.close()
    (OUTPUT/"layout.json").write_text(json.dumps({"issues":issues,"axe":axe},ensure_ascii=False,indent=2))
    print("Layout issues",len(issues),issues[:5],"Axe pages with violations",len(axe))
    assert not issues,issues[:10]
    assert not axe,"Inspect test-results/layout.json"
    assert not session.responses,session.responses

if __name__=="__main__":
    with running() as session:
        layout(session)
