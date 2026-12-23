import os, json, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response, jsonify
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap, context_snap, contacts_data, action_en_cours, map_bytes_3ds = None, None, [], None, None
chat_ouvert_id, est_connecte = -1, False
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."
etat_login = "En attente de connexion..."

P = "ht" + "tps://"
SNAP_WEB = P + "web" + "." + "snapchat" + "." + "com"
SNAP_LOGIN = P + "accounts" + "." + "snapchat" + "." + "com/accounts/login?continue=" + SNAP_WEB
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", P + "snap3ds-shell" + "." + "onrender" + "." + "com")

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
    ImageDraw.Draw(im).text((160, 195), msg, fill=(255, 252, 0))
    buf = BytesIO()
    im.save(buf, format="JPEG", quality=70)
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
    global page_snap, context_snap, contacts_data, action_en_cours, chat_ouvert_id, dernier_chat_texte, est_connecte, map_bytes_3ds, etat_login
    time.sleep(3)
    os.makedirs("./uploads", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--no-zygote", "--single-process", "--disable-blink-features=AutomationControlled", "--js-flags=--max-old-space-size=192", "--renderer-process-limit=1", "--disk-cache-size=1", "--media-cache-size=1", "--disable-extensions", "--disable-background-networking", "--disable-default-apps", "--disable-sync", "--no-first-run"])
        context_snap = browser.new_context(viewport={"width": 1000, "height": 660}, user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        page_snap = context_snap.new_page()
        context_snap.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        if os.path.exists("./session_snap.json"):
            try:
                with open("./session_snap.json", "r", encoding="utf-8") as sf:
                    st = json.load(sf)
                if "cookies" in st: context_snap.add_cookies(st["cookies"])
                page_snap.goto(SNAP_WEB, timeout=60000)
            except Exception:
                page_snap.goto(SNAP_LOGIN, timeout=60000)
        else:
            try: page_snap.goto("about:blank")
            except Exception: pass
        while True:
            try:
                est_connecte = (page_snap.locator('[role="listitem"]').count() > 0)
                if est_connecte:
                    if not os.path.exists("./session_snap.json"):
                        try: context_snap.storage_state(path="./session_snap.json")
                        except Exception: pass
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
                            if os.path.exists("./session_snap.json"): os.remove("./session_snap.json")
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
                                if (r.left < 360 && r.width > 150 && r.top > 100 && r.top < 650 && r.height > 36 && r.height < 95) {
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
                    elif act["type"] == "login":
                        print("[SNAP3DS] Connexion autonome en cours...", flush=True)
                        etat_login = "Ouverture page Snapchat..."
                        u_val, p_val = act.get("user", ""), act.get("pass", "")
                        act["user"], act["pass"] = "", ""
                        page_snap.goto(SNAP_LOGIN, timeout=45000)
                        time.sleep(2.0)
                        for btxt in ["Accepter tout", "Accept All", "Accepter", "Accept"]:
                            try:
                                ck = page_snap.locator(f"button:has-text('{btxt}')").first
                                if ck.count() > 0 and ck.is_visible(): ck.click(); time.sleep(0.8)
                            except Exception: pass
                        u_in = page_snap.locator("input[name='username'], input[name='accountIdentifier'], input[type='text'], input[type='email']").first
                        if u_in.count() > 0:
                            etat_login = "Envoi identifiant..."
                            u_in.fill(u_val)
                            u_val = ""
                            time.sleep(0.4)
                            page_snap.keyboard.press("Enter")
                            time.sleep(2.5)
                        p_in = page_snap.locator("input[type='password']").first
                        if p_in.count() > 0:
                            etat_login = "Envoi mot de passe..."
                            p_in.fill(p_val)
                            p_val = ""
                            time.sleep(0.4)
                            page_snap.keyboard.press("Enter")
                            etat_login = "Verification Snapchat..."
                            time.sleep(4.0)
                        u_val, p_val = "", ""
                        for _ in range(2):
                            for btn_txt in ["Continuer", "Continue", "Suivant", "Next", "Pas maintenant", "Not now"]:
                                try:
                                    b = page_snap.locator(f"button:has-text('{btn_txt}')").first
                                    if b.count() > 0 and b.is_visible(): b.click(); time.sleep(1.2)
                                except Exception: pass
                        if "https://snapchat.com" not in page_snap.url:
                            try: page_snap.goto(SNAP_WEB, timeout=25000); time.sleep(2.5)
                            except Exception: pass
                        if page_snap.locator('[role="listitem"]').count() > 0:
                            etat_login = "Connecte !"
                        else:
                            titre = nettoyer(page_snap.title(), "")
                            corps = nettoyer((page_snap.inner_text("body") or "")[:90], "")
                            low = (titre + " " + corps).lower()
                            if "captcha" in low or "robot" in low or "puzzle" in low or "arkose" in low:
                                etat_login = "Captcha anti-robot affiche"
                            elif "incorrect" in low or "wrong" in low or "introuvable" in low or "not found" in low:
                                etat_login = "Identifiant ou mdp incorrect"
                            elif "suspect" in low or "suspicious" in low or "email" in low or "code" in low:
                                etat_login = "Verif. nouvel appareil (Code Email)"
                            else:
                                etat_login = f"Etat Snap: {titre or corps[:32]}"
                    elif act["type"] == "code_2fa":
                        etat_login = "Verification du code..."
                        c_in = page_snap.locator("input[type='text'], input[type='tel'], input[type='number'], input[name*='code' i]").first
                        if c_in.count() > 0:
                            c_in.fill(act["code"])
                            time.sleep(0.5)
                            page_snap.keyboard.press("Enter")
                            time.sleep(4.0)
                        if "https://snapchat.com" not in page_snap.url:
                            try: page_snap.goto(SNAP_WEB, timeout=25000); time.sleep(2.5)
                            except Exception: pass
                        if page_snap.locator('[role="listitem"]').count() > 0:
                            etat_login = "Connecte !"
                        else:
                            etat_login = "Code invalide ou expire"
                    elif act["type"] == "load_session" and os.path.exists("./session_snap.json"):
                        etat_login = "Chargement session PC..."
                        with open("./session_snap.json", "r", encoding="utf-8") as f:
                            st = json.load(f)
                        if "cookies" in st: context_snap.add_cookies(st["cookies"])
                        page_snap.goto(SNAP_WEB, timeout=60000)
                        time.sleep(3.0)
                        if page_snap.locator('[role="listitem"]').count() > 0:
                            etat_login = "Connecte !"
            except Exception: pass
            time.sleep(0.7)

@app.route("/")
def home(): return "Snap3DS Cloud Lite OK"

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
    try: return Response(page_snap.screenshot(type="jpeg", quality=55), mimetype="image/jpeg")
    except Exception: return Response(placeholder_jpeg("Chargement..."), mimetype="image/jpeg")

@app.route("/remote_act", methods=["POST"])
def remote_act():
    global action_en_cours; action_en_cours = request.json or {}; time.sleep(0.7); return jsonify({"ok": True})

@app.route("/do_cookies", methods=["POST"])
def do_cookies():
    global context_snap, page_snap
    raw = (request.json or {}).get("cookies", "").strip()
    if context_snap and raw:
        try:
            ck = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/"), "secure": bool(c.get("secure", True))} for c in json.loads(raw)]
            context_snap.add_cookies(ck); page_snap.goto(SNAP_WEB); return jsonify({"ok": True})
        except Exception as e: return jsonify({"ok": False, "err": str(e)})
    return jsonify({"ok": False, "err": "Vide"})

@app.route("/connect_tel")
def connect_tel():
    return '''<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Snap3DS</title><style>*{box-sizing:border-box;font-family:-apple-system,sans-serif;}body{margin:0;background:#FFFC00;color:#111;display:flex;flex-direction:column;align-items:center;padding:16px;}h1{font-size:20px;font-weight:800;margin:4px 0 10px;}.pill{font-size:12px;font-weight:700;padding:5px 14px;border-radius:20px;background:#111;color:#FFFC00;margin-bottom:12px;}.pill.ok{background:#10B981;color:#fff;}.card{background:#fff;border-radius:22px;padding:14px;width:100%;max-width:430px;box-shadow:0 10px 25px rgba(0,0,0,.08);}#scr{width:100%;border-radius:12px;border:2px solid #111;cursor:crosshair;}.bar{display:flex;gap:8px;margin-top:10px;}input,textarea{width:100%;padding:11px;border:1.5px solid #ddd;border-radius:12px;font-size:14px;}.btn{border:none;border-radius:12px;padding:11px 14px;font-weight:700;font-size:13px;cursor:pointer;}.b-blk{background:#111;color:#FFFC00;}.b-blu{background:#0FADFF;color:#fff;}.b-gry{background:#F3F4F6;color:#111;}.tools{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:8px;}details{max-width:430px;width:100%;margin-top:10px;font-size:12px;text-align:center;}</style></head><body><h1>👻 Snap3DS • Liaison Console</h1><div id="st" class="pill">Connexion au serveur...</div><div class="card"><img id="scr" src="/screen_debug" onclick="clk(event)"><form class="bar" onsubmit="snd(event)"><input id="tx" placeholder="Identifiant ou mot de passe"><button class="btn b-blk" type="submit">Envoyer</button></form><div class="tools"><button class="btn b-blu" onclick="key('Enter')">Entree</button><button class="btn b-gry" onclick="key('Backspace')">Effacer</button><button class="btn b-gry" onclick="act({type:'reload'})">Page Login</button></div></div><details><summary>Options avancees (Session navigateur)</summary><div class="card" style="margin-top:8px;"><textarea id="ck" rows="3" placeholder="JSON..."></textarea><button class="btn b-blk" style="width:100%;margin-top:8px;" onclick="sndCk()">Valider la session</button></div></details><script>function raf(){document.getElementById('scr').src='/screen_debug?t='+Date.now();}function chk(){fetch('/status_json').then(r=>r.json()).then(d=>{const p=document.getElementById('st');if(d.connected){p.textContent='Console liee ! Regarde ta 2DS';p.className='pill ok';}else if(d.ready){p.textContent='Pret • Connecte-toi ci-dessous';p.className='pill';}}).catch(()=>{});}setInterval(()=>{raf();chk();},3500);chk();function act(p){return fetch('/remote_act',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p)}).then(()=>setTimeout(raf,500));}function clk(e){const r=e.target.getBoundingClientRect();act({type:'click',x:Math.round((e.clientX-r.left)/r.width*1000),y:Math.round((e.clientY-r.top)/r.height*660)});}function snd(e){e.preventDefault();const i=document.getElementById('tx');if(!i.value)return;act({type:'type',txt:i.value});i.value='';}function key(k){act({type:'key',k:k});}function sndCk(){const v=document.getElementById('ck').value;fetch('/do_cookies',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cookies:v})}).then(r=>r.json()).then(d=>{alert(d.ok?'Session liee !':'Erreur : '+d.err);chk();raf();});}</script></body></html>'''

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


@app.route("/import_session", methods=["POST"])
def import_session():
    global action_en_cours
    with open("./session_snap.json", "w", encoding="utf-8") as f:
        f.write(request.data.decode("utf-8"))
    action_en_cours = {"type": "load_session"}
    return "SESSION_OK"


@app.route("/login", methods=["GET", "POST"])
def login_3ds():
    global action_en_cours, etat_login
    u, pw = "", ""
    raw = request.get_data(as_text=True) or ""
    if "\n" in raw:
        u, pw = raw.split("\n", 1)
    elif "|" in raw:
        u, pw = raw.split("|", 1)
    if not u or not pw:
        u = request.args.get("u", "")
        pw = request.args.get("p", "")
    u, pw = u.strip(), pw.strip()
    if u and pw:
        etat_login = "Identifiants recus..."
        action_en_cours = {"type": "login", "user": u, "pass": pw}
        return "OK", 200
    return f"BAD_REQ(len={len(raw)})", 400

@app.route("/verify_code", methods=["GET", "POST"])
def verify_code():
    global action_en_cours, etat_login
    cd = (request.get_data(as_text=True) or request.args.get("c", "")).strip()
    if cd:
        etat_login = "Code recu, validation..."
        action_en_cours = {"type": "code_2fa", "code": cd}
        return "OK", 200
    return "ERR", 400

@app.route("/login_status")
def login_status():
    return etat_login

threading.Thread(target=worker, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
