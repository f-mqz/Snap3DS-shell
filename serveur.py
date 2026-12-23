import os, json, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response
from PIL import Image
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap, context_snap, contacts_data, action_en_cours, map_bytes_3ds = None, None, [], None, None
chat_ouvert_id, est_connecte = -1, False
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."
H = "https://"
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", H + "snap3ds-shell" + ".onrender.com")
SNAP_WEB = H + "https://snapchat.com"
SNAP_LOGIN = H + "https://snapchat.com" + SNAP_WEB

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
    os.makedirs("./uploads", exist_ok=True)
    with sync_playwright() as p:
        context_snap = p.chromium.launch_persistent_context(user_data_dir="./session_snap", headless=("RENDER" in os.environ), viewport={"width": 1280, "height": 800}, permissions=["camera", "microphone", "geolocation"], user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
        page_snap = context_snap.pages[0]
        page_snap.goto(SNAP_WEB)
        while True:
            try:
                est_connecte = (page_snap.locator('[role="listitem"]').count() > 0)
                if est_connecte:
                    if action_en_cours is not None:
                        act = action_en_cours
                        action_en_cours = None
                        if act["type"] == "map":
                            mb = page_snap.locator('[aria-label*="Carte" i], [aria-label*="Map" i]').first
                            if mb.count() > 0: mb.click()
                            else: page_snap.mouse.click(65, 765)
                            time.sleep(2.0)
                            shot = page_snap.screenshot(clip={"x": 360, "y": 60, "width": 900, "height": 700})
                            map_bytes_3ds = img_3ds(Image.open(BytesIO(shot)), 200, 140)
                            cb = page_snap.locator('[aria-label*="Chat" i]').first
                            if cb.count() > 0: cb.click()
                            else: page_snap.mouse.click(145, 765)
                        elif act["type"] == "logout":
                            context_snap.clear_cookies()
                            page_snap.goto(SNAP_LOGIN)
                            est_connecte = False
                        elif act["id"] < len(contacts_data):
                            c = contacts_data[act["id"]]
                            if chat_ouvert_id != act["id"]:
                                page_snap.mouse.click(c['x'], c['y'])
                                chat_ouvert_id = act["id"]
                                time.sleep(0.9)
                            if act["type"] == "envoyer":
                                z = page_snap.locator('[role="textbox"], [contenteditable="true"], textarea').last
                                if z.count() > 0: z.click(force=True)
                                time.sleep(0.2)
                                page_snap.keyboard.type(act["msg"], delay=15)
                                page_snap.keyboard.press("Enter")
                                time.sleep(0.6)
                            elif act["type"] == "upload":
                                inp = page_snap.locator('input[type="file"]').first
                                if inp.count() > 0:
                                    inp.set_input_files(act["filepath"])
                                    time.sleep(1.5)
                                    page_snap.keyboard.press("Enter")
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
                                if (r.left < 360 && r.width > 150 && r.top > 130 && r.top < 780 && r.height > 38 && r.height < 95) {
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
                            for i, it in enumerate(items):
                                it['nom'] = nettoyer(it['nom'], f"Ami {i+1}")[:18]
                                it['sub'] = nettoyer(it['sub'], "Appuie pour lire")[:24]
                            contacts_data = items
            except Exception:
                pass
            time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Cloud v4.1 Actif !"

@app.route("/auth_status")
def auth_status(): return "1" if est_connecte else "0"

@app.route("/qr_grid")
def qr_grid():
    qr = qrcode.QRCode(border=1)
    qr.add_data(PUBLIC_URL + "/connect_tel")
    qr.make(fit=True)
    mat = qr.get_matrix()
    return f"{len(mat)}\n" + "\n".join("".join("1" if c else "0" for c in r) for r in mat)

@app.route("/screen_debug")
def screen_debug():
    return Response(page_snap.screenshot(), mimetype="image/png") if page_snap else ("Attente", 503)

@app.route("/map_img")
def get_map_img():
    global action_en_cours
    action_en_cours = {"type": "map"}
    time.sleep(2.5)
    return Response(map_bytes_3ds, mimetype="application/octet-stream") if map_bytes_3ds else ("Err", 404)

@app.route("/logout")
def do_logout():
    global action_en_cours
    action_en_cours = {"type": "logout"}
    time.sleep(1.0)
    return "OK"

@app.route("/connect_tel")
def connect_tel():
    return '''<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Snap3DS</title>
    <style>
    body{margin:0;background:#FFFC00;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:#16161A;display:flex;flex-direction:column;align-items:center;padding:24px 16px;}
    .logo{width:64px;height:64px;background:#fff;border-radius:18px;display:flex;align-items:center;justify-content:center;font-size:34px;box-shadow:0 8px 20px rgba(0,0,0,0.08);margin-bottom:12px;}
    h1{font-size:22px;margin:0 0 6px;font-weight:800;}
    p.sub{margin:0 0 20px;font-size:14px;color:#444;text-align:center;}
    .card{background:#fff;border-radius:24px;padding:20px;width:100%;max-width:380px;box-shadow:0 10px 25px rgba(0,0,0,0.07);margin-bottom:16px;box-sizing:border-box;}
    .badge{display:inline-block;background:#0FADFF;color:#fff;font-size:11px;font-weight:700;padding:4px 10px;border-radius:12px;margin-bottom:8px;text-transform:uppercase;}
    textarea,input{width:100%;box-sizing:border-box;border:1.5px solid #E5E7EB;border-radius:14px;padding:12px;font-size:14px;margin-top:8px;outline:none;}
    textarea:focus,input:focus{border-color:#0FADFF;}
    .btn{width:100%;border:none;border-radius:24px;padding:14px;font-size:15px;font-weight:700;cursor:pointer;margin-top:12px;transition:transform 0.1s;}
    .btn:active{transform:scale(0.98);}
    .btn-dark{background:#16161A;color:#FFFC00;}
    .btn-blue{background:#0FADFF;color:#fff;}
    .btn-paste{background:#F3F4F6;color:#16161A;padding:10px;font-size:13px;margin-top:8px;}
    .steps{text-align:left;font-size:13px;color:#555;line-height:1.5;margin:8px 0;}
    .debug{color:#16161A;font-size:13px;font-weight:600;text-decoration:none;background:rgba(255,255,255,0.6);padding:10px 18px;border-radius:20px;}
    </style></head><body>
    <div class="logo">👻</div>
    <h1>Snap3DS Cloud</h1>
    <p class="sub">Lie ton compte Snapchat a ta Nintendo Old 2DS</p>
    <div class="card">
      <span class="badge">Recommande • Sans blocage</span>
      <div class="steps"><b>1.</b> Ouvre <b>https://snapchat.com</b> sur ton PC.<br><b>2.</b> Clique sur l'extension <b>Cookie-Editor</b> &rarr; <b>Export</b>.<br><b>3.</b> Colle le resultat ci-dessous :</div>
      <form action="/do_cookies" method="POST">
        <textarea id="ck" name="cookies" rows="3" placeholder='[{"name":"sc-a-session",...}]'></textarea>
        <button type="button" class="btn btn-paste" onclick="navigator.clipboard.readText().then(t=>document.getElementById('ck').value=t)">📋 Coller depuis le presse-papier</button>
        <button type="submit" class="btn btn-dark">Connecter ma 2DS</button>
      </form>
    </div>
    <div class="card">
      <span class="badge" style="background:#F23C57;">Alternative</span>
      <form action="/do_login" method="POST">
        <input name="user" placeholder="Pseudo ou adresse e-mail">
        <input name="pwd" type="password" placeholder="Mot de passe">
        <button type="submit" class="btn btn-blue">Connexion par identifiants</button>
      </form>
    </div>
    <a class="debug" href="/screen_debug" target="_blank">👁️ Voir l'ecran du serveur en direct</a>
    </body></html>'''

@app.route("/do_cookies", methods=["POST"])
def do_cookies():
    global context_snap, page_snap
    raw = request.form.get("cookies", "").strip()
    if context_snap and raw:
        try:
            ck = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/"), "secure": bool(c.get("secure", True))} for c in json.loads(raw)]
            context_snap.add_cookies(ck)
            page_snap.goto(SNAP_WEB)
            return '<body style="background:#FFFC00;font-family:sans-serif;text-align:center;padding:50px;"><h1>✅ C\'est tout bon !</h1><p>Regarde l\'ecran de ta Old 2DS, tes discussions arrivent dans 5 secondes.</p></body>'
        except Exception as e:
            return f"Erreur JSON : {e}"
    return "Aucun cookie recu."

@app.route("/do_login", methods=["POST"])
def do_login():
    global page_snap
    u, p = request.form.get("user", ""), request.form.get("pwd", "")
    if page_snap and u and p:
        try:
            page_snap.goto(SNAP_LOGIN)
            time.sleep(2)
            page_snap.locator('input[name="accountIdentifier"], input[type="text"]').first.fill(u)
            page_snap.keyboard.press("Enter")
            time.sleep(2)
            page_snap.locator('input[type="password"]').first.fill(p)
            page_snap.keyboard.press("Enter")
        except Exception:
            pass
    return '<body style="background:#FFFC00;font-family:sans-serif;text-align:center;padding:50px;"><h2>Identifiants envoyes !</h2><p><a href="/screen_debug">Clique ici pour voir l\'ecran du serveur</a> (validation ou captcha).</p></body>'

@app.route("/amis")
def get_amis(): return "\n".join([f"{c['statut']}|{c['nom']}|{c['sub']}" for c in contacts_data]) if contacts_data else "0|Chargement...|Connexion"

@app.route("/chat_live")
def get_chat_live(): return dernier_chat_texte

@app.route("/ouvrir")
def ouvrir_chat():
    global action_en_cours, dernier_chat_texte
    action_en_cours = {"type": "ouvrir", "id": int(request.args.get("id", "0"))}
    time.sleep(1.2)
    return dernier_chat_texte

@app.route("/envoyer", methods=["POST"])
def envoyer_msg():
    global action_en_cours
    action_en_cours = {"type": "envoyer", "id": int(request.args.get("id", "0")), "msg": request.data.decode("utf-8", errors="ignore").strip()}
    time.sleep(1.4)
    return "OK"

@app.route("/upload", methods=["POST"])
def upload_media():
    global action_en_cours
    path = os.path.join("./uploads", f"{int(time.time())}_{nettoyer(request.args.get('name', 'snap.bin'), 'snap.bin')}")
    with open(path, "wb") as f: f.write(request.data)
    action_en_cours = {"type": "upload", "id": int(request.args.get("id", "0")), "filepath": os.path.abspath(path)}
    time.sleep(1.8)
    return "OK"

@app.route("/call")
def trigger_call():
    global action_en_cours
    action_en_cours = {"type": "call_" + request.args.get("mode", "audio"), "id": int(request.args.get("id", "0"))}
    time.sleep(1.0)
    return "OK"

threading.Thread(target=worker, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
