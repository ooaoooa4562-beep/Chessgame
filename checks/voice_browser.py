"""Exercise the production MP3 player, offline cache and device speech adapter."""

from .session import running
from .browser import moves


def check(session):
    page = session.page(width=360, height=740, touch=True)
    page.evaluate("""()=>{
      window.played=0;
      document.addEventListener("playing", e=>{
        if (e.target.src?.startsWith('blob:')) played++;
      },true);
      const start=AudioBufferSourceNode.prototype.start;
      AudioBufferSourceNode.prototype.start=function(...args){
        const result=start.apply(this,args);
        if (args.length===3 && this.buffer && this.context.state==="running") played++;
        return result;
      };
      const original=HTMLMediaElement.prototype.play;
      HTMLMediaElement.prototype.play=function(){
        if (this.src.startsWith("blob:")) this.onplaying=()=>played++;
        return original.call(this);
      };
    }""")
    page.click("#settingsOpen")
    page.click("#voiceToggle")
    page.check("#v-enabled")
    page.wait_for_selector("#vSave:visible")
    for width in [320, 360, 768, 1280]:
        page.set_viewport_size({"width": width, "height": 740})
        assert page.evaluate("voiceDialog.scrollWidth<=voiceDialog.clientWidth+1")
    page.click("#vTest")
    page.wait_for_function("played>0")
    page.click("#vSave")
    page.wait_for_function("vProgress.value>0")
    page.evaluate("vSave.click()")
    page.wait_for_function("!document.querySelector('#v-language').disabled")
    if page.is_visible("#vSave"):
        page.click("#vSave")
    page.wait_for_function("vProgress.value===vProgress.max && vSave.hidden")
    assert page.evaluate("vProgress.value>0")
    page.context.set_offline(True)
    assert page.evaluate("""async()=>{
        const pack=await VoicePacks.open("ru-m");
        const text=Object.keys(pack.clips).at(-1);
        const clips=await VoicePacks.clips(pack,[text]);
        return clips[0].size>256;
    }""")
    page.context.set_offline(False)
    page.click("#vRemove")
    page.wait_for_function("vProgress.value===0 && vRemove.hidden")
    print("Responsive layout, real MP3, download, offline playback bytes and removal OK")
    for lang in ("en", "uz"):
        page.select_option("#v-language", lang)
        page.wait_for_selector("#vSave:visible")
        n = page.evaluate("played")
        page.click("#vTest")
        page.wait_for_function("n=>played>n", arg=n)
        page.select_option("#v-voice", "f")
        page.wait_for_function("vSize.textContent.includes('Нет записей')")
    page.select_option("#v-language", "ru")
    page.select_option("#v-voice", "f")
    page.select_option("#v-style", "3")
    page.uncheck("#v-menus")
    page.reload()
    page.wait_for_function("authReady")
    page.click("#settingsOpen")
    page.click("#voiceToggle")
    assert page.is_checked("#v-enabled")
    assert page.input_value("#v-language") == "ru"
    assert page.input_value("#v-style") == "3"
    assert page.input_value("#v-voice") == "f"
    page.evaluate("""()=>{
        window.said=[];
        Object.defineProperty(window,"speechSynthesis",{value:{
          getVoices:()=>[],cancel(){},speak(u){said.push(u.text);setTimeout(()=>u.onend?.(),10)}
        }});
        window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
    }""")
    page.click("#vTest")
    page.wait_for_function("said.length>0")
    page.click("#vClose")
    page.click("#settingsClose")
    page.click("[data-mode=local]")
    page.wait_for_function("state && !busy")
    moves(page, "f2f3", "e7e5", "g2g4", "d8h4")
    page.wait_for_selector("#resultDialog[open]")
    page.wait_for_function("said.some(x=>x.includes('Шах и мат'))")
    page.click("#voiceReport")
    page.wait_for_function("said.some(x=>x.includes('Всего полуходов. 4'))")
    assert page.evaluate("said.filter(x=>x.includes('Шах и мат')).length") == 2
    print(
        "EN/UZ MP3 previews, selection, persistence and simulated device speech for mate/report OK"
    )


if __name__ == "__main__":
    with running() as session:
        check(session)
