"""Exercise real Web Audio nodes, the mixer and in-game transitions in Chromium."""

from .session import running, OUTPUT
from .browser import center, moves


def observe(p):
    p.context.add_init_script(
        script="""
      window.heard=[];
      window.nodesStarted=0;
      const start=AudioBufferSourceNode.prototype.start;
      AudioBufferSourceNode.prototype.start=function(...args){
        const r=start.apply(this,args);
        if(this.buffer && this.context.state==='running')nodesStarted++;
        return r;
      };
      document.addEventListener("nex:audio",({detail})=>heard.push(detail.id))
    """
    )
    p.reload()
    p.wait_for_function("authReady && !busy && typeof NexAudio!=='undefined'")
    assert p.evaluate(
        "nodesStarted===0 && !performance.getEntriesByType('resource').some(r=>r.name.includes('.mp3'))"
    )


def library(p):
    p.click("#settingsOpen")
    p.click("#mixerTitle")
    p.wait_for_function("heard.includes(91)")
    assert p.locator("#soundPicker option").count() == 100
    assert p.locator("#mixerRows input").count() == 4
    assert p.evaluate(
        "$('settingsDialog').scrollWidth<=$('settingsDialog').clientWidth+1"
    )
    p.screenshot(path=OUTPUT / "sound-library.png")
    # Start every selection using the same button as the user. Playback may
    # be interrupted after start; audio_files.py separately decodes every sample.
    for first in range(1, 101, 10):
        started = p.evaluate(
            """async first=>{
          const result=[];
          for(let id=first;id<first+10;id++){
            const picker=$('soundPicker');
            picker.value=id;
            picker.dispatchEvent(new Event("change"));
            if($('audition').disabled)throw Error("Unexpected mute "+id);
            const before=nodesStarted;
            await new Promise((resolve,reject)=>{
              const timer=setTimeout(()=>reject(Error("Audio timeout "+id+" "+$('audioNotice').innerText)),6000);
              function got({detail}){
                if(detail.id!==id)return;
                if(nodesStarted<=before || detail.duration<=0)reject(Error("No node "+id));
                clearTimeout(timer);document.removeEventListener("nex:audio",got);
                resolve();
              }
              document.addEventListener("nex:audio",got);
              $('audition').click();
            });
            result.push(id);
          }
          $('audition').click();
          return result;
        }""",
            first,
        )
        assert started == list(range(first, first + 10)), started
    print("All 100 mixer selections started actual AudioBufferSourceNodes")
    p.evaluate("""()=>{
        for(const [group,volume] of Object.entries({music:0,fx:62,alerts:35,ui:10})){
            const input=$("volume-"+group);
            input.value=volume;input.dispatchEvent(new Event('input'));
        }
    }""")
    p.click("#soundToggle")
    p.reload()
    p.wait_for_function("authReady")
    p.click("#settingsOpen")
    p.wait_for_timeout(330)
    assert p.evaluate("!NexAudio.enabled && nodesStarted===0")
    assert p.evaluate(
        "[...document.querySelectorAll('#mixerRows input')].map(x=>Number(x.value))"
    ) == [62, 0, 35, 10]
    p.click("#soundToggle")
    p.click("#settingsClose")
    print("No autoplay, master mute, independent channel settings and persistence OK")


def transitions(p):
    p.click("[data-mode=local]")
    p.wait_for_function("state && !busy")
    cdp = p.context.new_cdp_session(p)
    for dest in ("f5", "f3"):
        for kind, square in [
            ("touchStart", "f2"),
            ("touchMove", dest),
            ("touchEnd", dest),
        ]:
            x, y = center(p, square)
            cdp.send(
                "Input.dispatchTouchEvent",
                {
                    "type": kind,
                    "touchPoints": [] if kind == "touchEnd" else [{"x": x, "y": y}],
                },
            )
            if kind == "touchMove":
                p.wait_for_timeout(70)
        if dest == "f5":
            p.wait_for_function("[7,8,10,20].every(id=>heard.includes(id))")
            assert p.evaluate("!drag && !state.moves.length")
    cdp.detach()
    p.wait_for_function("!busy && state.moves.length===1")
    p.wait_for_function("heard.includes(1)")
    p.evaluate("async()=>{for(let i=0;i<5;i++)accept(await api('room/'+state.id))}")
    assert p.evaluate("heard.filter(n=>n===1).length===1")
    moves(p, "e7e5", "g2g4", "d8h4")
    p.wait_for_function("heard.includes(24)")
    p.evaluate("async()=>{for(let i=0;i<5;i++)accept(await api('room/'+state.id))}")
    p.wait_for_timeout(550)
    assert p.evaluate("[1,5,24,50,65].map(id=>heard.filter(x=>x===id).length)") == [
        3,
        1,
        1,
        1,
        1,
    ], p.evaluate("heard")
    p.evaluate("""()=>{
      const local={...state,id:"audio-clock",mode:"local",result:"",seconds:90};
      for(const ms of [90000,61000,59990,57000,30000,29500,10000,9900,5000,4900,1000,500,1000])
        GameAudio.clock(local,ms,true);
    }""")
    p.wait_for_function("[43,44,45,46,47].every(id=>heard.includes(id))")
    assert p.evaluate("[43,44,45,46,47].every(id=>heard.filter(x=>x===id).length===1)")
    print(
        "Touch drag and return, clock thresholds, local move confirmation, repeated snapshots and mate OK"
    )


def presence(s):
    a = s.page(9111, "A")
    b = s.page(9112, "B")
    observe(a)
    a.click("[data-mode=friend]")
    a.wait_for_function("state?.waiting && socket?.readyState===1")
    room = a.evaluate("state.id")
    b.evaluate("id=>join(id)", room)
    a.wait_for_function("!state.waiting && heard.includes(52)")
    b.wait_for_function("socket?.readyState===1")
    moves(a, "e2e4")
    b.wait_for_function("state.moves.length===1")
    for sq in ("g1", "f3"):
        a.mouse.click(*center(a, sq))
    a.wait_for_function("premove==='g1f3' && heard.includes(37)")
    a.mouse.click(*center(a, "a3"))
    a.wait_for_function("!premove && heard.includes(38)")
    moves(b, "e7e5")
    a.wait_for_function("state.moves.length===2 && heard.filter(x=>x===1).length===2")
    a.check("#allowWatch")
    a.wait_for_function("!busy && state.watch_allowed")
    b.check("#allowWatch")
    a.wait_for_function("state.watch_public")
    # Cross an entire idle Redis blocking-pop interval before joining.
    a.wait_for_timeout(5600)
    assert a.evaluate("socket?.readyState===1 && !heard.includes(58)")
    visitor = s.page(9113, "C")
    visitor.click("[data-tab=watch]")
    visitor.click("#watchList button")
    a.wait_for_function("heard.includes(63)")
    visitor.click("#closeWatch")
    a.wait_for_function("heard.includes(64)")
    visitor.context.close()
    b.click("#leave")
    b.click("#questionYes")
    a.wait_for_function("heard.includes(56)")
    b.click("#resumeGame")
    a.wait_for_function("heard.includes(57)")
    assert a.evaluate("[1,52,56,57].map(id=>heard.filter(x=>x===id).length)") == [
        2,
        1,
        1,
        1,
    ]
    print(
        "Real sockets, premove and cancel, moves once, spectator in/out, opponent joined, left and reconnected OK"
    )


if __name__ == "__main__":
    with running() as session:
        try:
            p = session.page(width=360, height=740, touch=True)
            observe(p)
            library(p)
            transitions(p)
            p.context.close()
            presence(session)
            assert not session.responses, session.responses
        except Exception:
            session.capture("audio-error")
            raise
