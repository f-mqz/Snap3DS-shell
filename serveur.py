import os, json, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response, jsonify
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap, context_snap, contacts_data, action_en_cours, map_bytes_3ds = None, None, [], None, None
chat_ouvert_id, est_connecte = -1, False
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."

P_HTTPS = "ht" + "tps://"
SNAP_WEB = P_HTTPS + "https://snapchat.com"
SNAP_LOGIN = P_HTTPS + "https://snapchat.com" + SNAP_WEB
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", P_HTTPS + "snap3ds-shell.onrender.com")

def nettoyer(txt, fallback=""):
    if not txt: return fallback
    nfkd = unicodedata.normalize('NFKD', txt)
    propre = "".join(ch for ch in nfkd.encode('ascii', 'ignore').decode('ascii') if 32 <= ord(ch) <= 126)
    res = " ".join(propre.split())
    return res if len(res) > 0 else fallback

def img_3ds(img_pil, w, h):
    img = img_pil.convert("RGB").resize((w, h))
    r, g, b = img.split()
    return Image.merge("RGB", (b, g, r)).rotate(-90, expand=True).tobytes()

def placeholder_jpeg(msg):
    im = Image.new("RGB", (640, 420), (24, 24, 28))
    d = ImageDraw.Draw(im)
    d.text((180, 195), msg, fill=(255, 252, 0))
    buf = BytesIO()
    im.save(buf, format="JPEG", quality=75)
    return buf.getvalue()

def lire_msgs():
    global page_snap
    msgs = page_snap.evaluate('''() => {
        const inp = document.querySelector('[role="textbox"], [contenteditable="true"], textarea');
        const minX = inp ? inp.getBoundingClientRect().left - 40 : 75;
        const m = [];
        const ign = ['Ouvert', 'Remis', 'Recu', 'Envoye', 'Nouveau Snap', 'Snap', 'Rejouer', 'Appuyer pour voir', 'Appuyer pour charger'];
        const igp = ['appareil photo', 'Envoyer un chat', 'Fermer', 'Appuyez', 'Cliquez', 'Enregistrer', 'Appel', 'Video', 'Audio', 'Profil', 'SNAPCHAT POUR LE WEB', 'A CREE LE GROUPE', 'VOTRE MESSAGE'];
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
        let n;
        while (n = w.nextNode()) {
            const t = (n.nodeValue || '').trim();
            if (/^\\d{1,2}:\\d{2}$/.test(t) || ign.some(e => t.toLowerCase() === e.toLowerCase())) continue;
            if (t.length > 0 && t.length < 500 && n.parentElement) {
                const r = n.parentElement.getBoundingClientRect();
                if (r.left >= minX && r.top > 85 && r.bottom < 665 && r.width > 0 && !igp.some(i => t.toLowerCase().includes(i.toLowerCase()))) {
                    const st = window.getComputedStyle(n.parentElement);
                    const isA = (t === 'MOI' || (st.textTransform === 'uppercase' && t.length < 25) || (parseInt(st.fontWeight) >= 600 && parseFloat(st.fontSize) <= 13 && t.length < 25));
                    const val = isA ? '@AUTEUR:' + t : t;
                    if (m[m.length - 1] !== val) m.push(val);
                }
            }
        }
        return m.slice(-40);
    }''')
    lignes = []
    for x in msgs:
        if x.startswith("@AUTEUR:"):
            a = nettoyer(x[8:])
            if a: lignes.append(f"[{a}]")
        else:
            p = nettoyer(x)
            if p: lignes.extend("  " + l for l in textwrap.wrap(p, width=35))
    return "\n".join(lignes[-50:]) if lignes else "  Aucun message texte recent."

def worker():
    global page_snap, context_snap, contacts_data, action_en_cours, chat_ouvert_id, dernier_chat_texte, est_connecte, map_bytes_3ds
    time.sleep(2)
    os.makedirs("./uploads", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--disable-extensions", "--js-flags=--max-old-space-size=256"])
        context_snap = browser.new_context(viewport={"width": 1024, "height": 680}, user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        page_snap = context_snap.new_page()
        try: page_snap.goto(SNAP_WEB, timeout=60000)
        except Exception: pass
        while True:
            try:
                est_connecte = (page_snap.locator('[role="listitem"]').count() > 0)
                if est_connecte:
                    if action_en_cours is not None:
                        act = action_en_cours; action_en_cours = None
                        if act["type"] == "map":
                            mb = page_snap.locator('[aria-label*="Carte" i], [aria-label*="Map" i]').first
                            if mb.count() > 0: mb.click()
                            time.sleep(2.0)
                            shot = page_snap.screenshot(clip={"x": 300, "y": 50, "width": 700, "height": 580})
                            map_bytes_3ds = img_3ds(Image.open(BytesIO(shot)), 200, 140)
                            cb = page_snap.locator('[aria-label*="Chat" i]').first
                            if cb.count() > 0: cb.click()
                        elif act["type"] == "logout":
                            context_snap.clear_cookies(); page_snap.goto(SNAP_LOGIN); est_connecte = False
                        elif act["id"] < len(contacts_data):
                            c = contacts_data[act["id"]]
                            if chat_ouvert_id != act["id"]: page_snap.mouse.click(c['x'], c['y']); chat_ouvert_id = act["id"]; time.sleep(0.9)
                            if act["type"] == "envoyer":
                                z = page_snap.locator('[role="textbox"], [contenteditable="true"], textarea').last
                                if z.count() > 0: z.click(force=True)
                                page_snap.keyboard.type(act["msg"], delay=15); page_snap.keyboard.press("Enter"); time.sleep(0.6)
                            elif act["type"] == "upload":
                                inp = page_snap.locator('input[type="file"]').first
                                if inp.count() > 0: inp.set_input_files(act["filepath"]); time.sleep(1.5); page_snap.keyboard.press("Enter")
                            elif act["type"] == "call_audio":
                                btn = page_snap.locator('[aria-label*="Appel" i], [aria-label*="Call" i]').first
                                if btn.count() > 0: btn.click()
                            dernier_chat_texte = lire_msgs()
                    else:
                        if chat_ouvert_id >= 0: dernier_chat_texte = lire_msgs()
                        items = page_snap.evaluate('''() => {
                            const res = [], vus = new Set();
                            document.querySelectorAll('[role="listitem"], [role="button"]').forEach(el => {
                                const r = el.getBoundingClientRect();
                                if (r.left < 360 && r.width > 150 && r.top > 100 && r.top < 660 && r.height > 36 && r.height < 95) {
                                    const txt = el.innerText || '';
                                    const l = txt.split('\\n').map(s => s.trim()).filter(s => s.length > 0 && s !== 'Rechercher');
                                    if (l.length > 0 && !vus.has(Math.round(r.top / 10))) {
                                        vus.add(Math.round(r.top / 10));
                                        let st = /nouveau snap/i.test(txt) ? 1 : (/nouveau|recu/i.test(txt) ? 2 : 0);
                                        res.push({ nom: l[0], statut: st, sub: l[1] || 'Appuie pour discuter', x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) });
                                    }
                                }
                            });
                            return res.slice(0, 7);
                        }''')
                        if items:
                            for i, it in enumerate(items): it['nom'] = nettoyer(it['nom'], f"Ami {i+1}")[:18]; it['sub'] = nettoyer(it['sub'], "Appuie pour lire")[:24]
                            contacts_data = items
                elif action_en_cours is not None:
                    act = action_en_cours; action_en_cours = None
                    if act["type"] == "click": page_snap.mouse.click(act["x"], act["y"])
                    elif act["type"] == "type": page_snap.keyboard.type(act["txt"], delay=20)
                    elif act["type"] == "key": page_snap.keyboard.press(act["k"])
                    elif act["type"] == "reload": page_snap.goto(SNAP_LOGIN)
            except Exception: pass
            time.sleep(0.6)

@app.route("/")
def home(): return "Snap3DS Cloud v5.0 Actif !"

@app.route("/auth_status")
def auth_status(): return "1" if est_connecte else "0"

@app.route("/status_json")
def status_json(): return jsonify({"ready": page_snap is not None, "connected": est_connecte})

@app.route("/qr_grid")
def qr_grid():
    qr = qrcode.QRCode(border=1); qr.add_data(PUBLIC_URL + "/connect_tel"); qr.make(fit=True); mat = qr.get_matrix()
    return f"{len(mat)}\n" + "\n".join("".join("1" if c else "0" for c in r) for r in mat)

@app.route("/screen_debug")
def screen_debug():
    if not page_snap: return Response(placeholder_jpeg("Demarrage du navigateur..."), mimetype="image/jpeg")
    try: return Response(page_snap.screenshot(type="jpeg", quality=60), mimetype="image/jpeg")
    except Exception: return Response(placeholder_jpeg("Chargement de la page..."), mimetype="image/jpeg")

@app.route("/remote_act", methods=["POST"])
def remote_act():
    global action_en_cours
    d = request.json or {}
    action_en_cours = d
    time.sleep(0.7)
    return jsonify({"ok": True})

@app.route("/do_cookies", methods=["POST"])
def do_cookies():
    global context_snap, page_snap
    raw = (request.json or {}).get("cookies", "").strip()
    if context_snap and raw:
        try:
            ck = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/"), "secure": bool(c.get("secure", True))} for c in json.loads(raw)]
            context_snap.add_cookies(ck)
            page_snap.goto(SNAP_WEB)
            return jsonify({"ok": True})
        except Exception as e: return jsonify({"ok": False, "err": str(e)})
    return jsonify({"ok": False, "err": "Vide"})

@app.route("/connect_tel")
def connect_tel():
    return '''<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1"><title>Snap3DS • Connexion</title>
<style>
*{box-sizing:border-box;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}
body{margin:0;background:#FFFC00;color:#111;display:flex;flex-direction:column;align-items:center;min-height:100vh;padding:18px 14px;}
.hdr{display:flex;align-items:center;gap:10px;margin-bottom:14px;}
.ghost{width:42px;height:42px;background:#fff;border-radius:14px;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 12px rgba(0,0,0,.08);}
h1{font-size:20px;font-weight:800;margin:0;letter-spacing:-0.3px;}
.pill{font-size:12px;font-weight:700;padding:5px 12px;border-radius:20px;background:#111;color:#FFFC00;margin-bottom:14px;transition:all .3s;}
.pill.ok{background:#10B981;color:#fff;}
.tabs{display:flex;background:rgba(0,0,0,.08);border-radius:16px;padding:4px;width:100%;max-width:440px;margin-bottom:12px;}
.tab{flex:1;padding:9px;border:none;border-radius:12px;background:transparent;font-weight:700;font-size:13px;cursor:pointer;color:#333;}
.tab.active{background:#fff;color:#111;box-shadow:0 2px 8px rgba(0,0,0,.08);}
.card{background:#fff;border-radius:24px;padding:16px;width:100%;max-width:440px;box-shadow:0 12px 30px rgba(0,0,0,.08);display:none;}
.card.active{display:block;}
.scr-wrap{position:relative;border-radius:14px;overflow:hidden;border:2px solid #111;background:#18181C;}
#scr{width:100%;display:block;cursor:crosshair;}
.dot{position:absolute;width:22px;height:22px;border-radius:50%;background:rgba(15,173,255,.6);border:2px solid #fff;transform:translate(-50%,-50%);pointer-events:none;display:none;}
.bar{display:flex;gap:8px;margin-top:12px;}
input,textarea{width:100%;padding:12px 14px;border:1.5px solid #E5E7EB;border-radius:14px;font-size:14px;outline:none;}
input:focus,textarea:focus{border-color:#0FADFF;}
.btn{border:none;border-radius:14px;padding:12px 16px;font-weight:700;font-size:13px;cursor:pointer;transition:transform .1s;}
.btn:active{transform:scale(.96);}
.b-blk{background:#111;color:#FFFC00;}
.b-blu{background:#0FADFF;color:#fff;}
.b-gry{background:#F3F4F6;color:#111;}
.tools{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px;}
.hint{font-size:12px;color:#666;margin:0 0 10px;line-height:1.4;}
</style></head><body>
<div class="hdr"><div class="ghost"><svg width="24" height="24" viewBox="0 0 24 24" fill="#111"><path d="M12 2c-3.5 0-6 2.5-6 6.2 0 1.2.2 2.2.3 2.8-.4.2-.9.3-1.3.3-.6 0-1 .4-1 .9 0 .6.6.9 1.4 1.1.3.1.5.2.5.4 0 .4-.8 1.5-2.6 2.1-.5.2-.8.5-.7.9.1.4.7.7 1.7.8.4 0 .6.2.7.6.2.7.5 1.1 1.1 1.1.5 0 1.1-.2 1.9-.2 1.1 0 2.1.8 4 .8s2.9-.8 4-.8c.8 0 1.4.2 1.9.2.6 0 .9-.4 1.1-1.1.1-.4.3-.6.7-.6 1-.1 1.6-.4 1.7-.8.1-.4-.2-.7-.7-.9-1.8-.6-2.6-1.7-2.6-2.1 0-.2.2-.3.5-.4.8-.2 1.4-.5 1.4-1.1 0-.5-.4-.9-1-.9-.4 0-.9-.1-1.3-.3.1-.6.3-1.6.3-2.8C18 4.5 15.5 2 12 2z"/></svg></div><h1>Snap3DS Cloud</h1></div>
<div id="st" class="pill">Connexion au serveur...</div>
<div class="tabs"><button class="tab active" onclick="sw(0,this)">Ecran Interactif</button><button class="tab" onclick="sw(1,this)">Import Cookie (Rapide)</button></div>
<div id="c0" class="card active">
<p class="hint">1. Touche un champ sur l'image pour le selectionner.<br>2. Ecris ci-dessous puis appuie sur <b>Envoyer</b> ou <b>Entree</b>.</p>
<div class="scr-wrap"><img id="scr" src="/screen_debug" onclick="clk(event)"><div id="dot" class="dot"></div></div>
<form class="bar" onsubmit="snd(event)"><input id="tx" placeholder="Pseudo, email ou mot de passe..." autocomplete="off"><button class="btn b-blk" type="submit">Envoyer</button></form>
<div class="tools"><button class="btn b-blu" onclick="key('Enter')">Entree</button><button class="btn b-gry" onclick="key('Backspace')">Effacer</button><button class="btn b-gry" onclick="act({type:'reload'})">Page Login</button></div>
</div>
<div id="c1" class="card">
<p class="hint">Si Snapchat bloque la connexion sur le serveur, exporte tes cookies depuis <b>https://snapchat.com</b> avec <b>Cookie-Editor</b> (JSON) et colle-les ici :</p>
<textarea id="ck" rows="4" placeholder='[{"name":"sc-a-session",...}]'></textarea>
<button class="btn b-blk" style="width:100%;margin-top:10px;" onclick="sndCk()">Connecter ma Old 2DS</button>
</div>
<script>
function sw(i,b){document.querySelectorAll('.tab').forEach(t=>t.classList.remove('active'));b.classList.add('active');document.querySelectorAll('.card').forEach((c,idx)=>c.classList.toggle('active',idx===i));}
function raf(){document.getElementById('scr').src='/screen_debug?t='+Date.now();}
function chk(){fetch('/status_json').then(r=>r.json()).then(d=>{const p=document.getElementById('st');if(d.connected){p.textContent='Connecte ! Regarde ta 2DS';p.className='pill ok';}else if(d.ready){p.textContent='Serveur pret • Connecte ton compte';p.className='pill';}else{p.textContent='Demarrage du navigateur...';}}).catch(()=>{});}
setInterval(()=>{raf();chk();},3500);chk();
function act(p){return fetch('/remote_act',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)}).then(()=>setTimeout(raf,500));}
function clk(e){const r=e.target.getBoundingClientRect(),dot=document.getElementById('dot');dot.style.left=(e.clientX-r.left)+'px';dot.style.top=(e.clientY-r.top)+'px';dot.style.display='block';setTimeout(()=>dot.style.display='none',700);act({type:'click',x:Math.round((e.clientX-r.left)/r.width*1024),y:Math.round((e.clientY-r.top)/r.height*680)});}
function snd(e){e.preventDefault();const i=document.getElementById('tx');if(!i.value)return;act({type:'type',txt:i.value});i.value='';}
function key(k){act({type:'key',k:k});}
function sndCk(){const v=document.getElementById('ck').value;fetch('/do_cookies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cookies:v})}).then(r=>r.json()).then(d=>{alert(d.ok?'Cookies envoyes ! Ta 2DS va se connecter.':'Erreur : '+d.err);chk();raf();});}
</script></body></html>'''

@app.route("/map_img")
def get_map_img():
    global action_en_cours; action_en_cours = {"type": "map"}; time.sleep(2.5)
    return Response(map_bytes_3ds, mimetype="application/octet-stream") if map_bytes_3ds else ("Err", 404)

@app.route("/logout")
def do_logout():
    global action_en_cours; action_en_cours = {"type": "logout"}; time.sleep(1.0); return "OK"

@app.route("/amis")
def get_amis(): return "\n".join([f"{c['statut']}|{c['nom']}|{c['sub']}" for c in contacts_data]) if contacts_data else "0|Chargement...|Connexion"

@app.route("/chat_live")
def get_chat_live(): return dernier_chat_texte

@app.route("/ouvrir")
def ouvrir_chat():
    global action_en_cours, dernier_chat_texte; action_en_cours = {"type": "ouvrir", "id": int(request.args.get("id", "0"))}; time.sleep(1.2); return dernier_chat_texte

@app.route("/envoyer", methods=["POST"])
def envoyer_msg():
    global action_en_cours; action_en_cours = {"type": "envoyer", "id": int(request.args.get("id", "0")), "msg": request.data.decode("utf-8", errors="ignore").strip()}; time.sleep(1.4); return "OK"

@app.route("/upload", methods=["POST"])
def upload_media():
    global action_en_cours
    path = os.path.join("./uploads", f"{int(time.time())}_{nettoyer(request.args.get('name', 'snap.bin'), 'snap.bin')}")
    with open(path, "wb") as f: f.write(request.data)
    action_en_cours = {"type": "upload", "id": int(request.args.get("id", "0")), "filepath": os.path.abspath(path)}; time.sleep(1.8); return "OK"

@app.route("/call")
def trigger_call():
    global action_en_cours; action_en_cours = {"type": "call_" + request.args.get("mode", "audio"), "id": int(request.args.get("id", "0"))}; time.sleep(1.0); return "OK"

threading.Thread(target=worker, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
