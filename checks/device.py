"""Regression checks for local claims, failed browser writes and voice fallback."""

from .session import running

with running() as session:
    page = session.page()
    page.evaluate("""async () => {
        let s=await DeviceGame.handle("new",{seconds:0, increment:0});
        const room="room/"+s.id;
        for(const move of "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1".split(" "))
            s=await DeviceGame.handle(room+"/move",{ply:s.moves.length, move});
        if(s.claim_move!=="f6g8") throw Error("Missing intended move");
        const save=Storage.prototype.setItem;
        try {
            Storage.prototype.setItem=()=>{ throw new DOMException("Full","QuotaExceededError"); };
            await DeviceGame.handle(room+"/claim-draw",{move:s.claim_move});
            if((await DeviceGame.handle(room)).result!=="1/2-1/2") throw Error("Stale browser state");
        } finally { Storage.prototype.setItem=save; }
    }""")
    page.evaluate("""() => {
      window.spoken=[];
      Object.defineProperty(window,'speechSynthesis',{value:{
        getVoices:()=>[], speak:u=>spoken.push([u.lang,u.text]),cancel(){}
      }});
      window.SpeechSynthesisUtterance=class {constructor(text){this.text=text}};
      $("voiceToggle").click();
    }""")
    page.wait_for_function("spoken.length>0")
    page.evaluate("playVoice('Шах')")
    assert page.evaluate("spoken.at(-1)") == ["ru-RU", "Шах"]
    page.evaluate("NexAudio.mute(false)")
    page.evaluate("playVoice('Ничья')")
    assert page.evaluate("spoken.at(-1)[1]") == "Шах"
    print("Device draw claim, quota fallback, voice routing and mute OK")
