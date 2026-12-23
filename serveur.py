import os, json, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response
from PIL import Image
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap, context_snap, contacts_data, action_en_cours, map_bytes_3ds = None, None, [], None, None
chat_ouvert_id, est_connecte = -1, False
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."

DOM_WEB = "web." + "snapchat.com"
DOM_ACC = "accounts." + "snapchat.com"
SNAP_WEB = "https://" + DOM_WEB
SNAP_LOGIN = "https://" + DOM_ACC + "/accounts/login?continue=" + SNAP_WEB
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", "https://snap3ds-shell.onrender.com")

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
    time.sleep(3)
    os.makedirs("./uploads", exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--disable-extensions", "--js-flags=--max-old-space-size=256"]
        )
        context_snap = browser.new_context(
            viewport={"width": 1024, "height": 680},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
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
                    elif act["type"] == "type": page_snap.keyboard.type(act["txt"], delay=20); page_snap.keyboard.press("Enter")
                    elif act["type"] == "reload": page_snap.goto(SNAP_LOGIN)
            except Exception: pass
            time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Cloud v4.4 Stable OK"

@app.route("/auth_status")
def auth_status(): return "1" if est_connecte else "0"

@app.route("/qr_grid")
def qr_grid():
    qr = qrcode.QRCode(border=1); qr.add_data(PUBLIC_URL + "/connect_tel"); qr.make(fit=True); mat = qr.get_matrix()
    return f"{len(mat)}\n" + "\n".join("".join("1" if c else "0" for c in r) for r in mat)

@app.route("/screen_debug")
def screen_debug():
    try: return Response(page_snap.screenshot(type="jpeg", quality=55), mimetype="image/jpeg") if page_snap else ("Demarrage du navigateur...", 503)
    except Exception: return ("Chargement...", 503)

@app.route("/remote_click")
def remote_click():
    global action_en_cours; action_en_cours = {"type": "click", "x": int(request.args.get("x", 0)), "y": int(request.args.get("y", 0))}; time.sleep(0.7); return "OK"

@app.route("/remote_type", methods=["POST"])
def remote_type():
    global action_en_cours; action_en_cours = {"type": "type", "txt": request.form.get("txt", "")}; time.sleep(0.7); return "OK"

@app.route("/remote_reload")
def remote_reload():
    global action_en_cours; action_en_cours = {"type": "reload"}; time.sleep(1.2); return "OK"

@app.route("/connect_tel")
def connect_tel():
    return '''<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Snap3DS</title><style>body{margin:0;background:#FFFC00;font-family:sans-serif;text-align:center;padding:12px;}.card{background:#fff;border-radius:20px;padding:12px;max-width:420px;margin:8px auto;}img{width:100%;border-radius:10px;border:2px solid #000;}input{width:64%;padding:10px;border-radius:12px;border:1px solid #ccc;}button{background:#000;color:#FFFC00;border:none;padding:10px 14px;border-radius:16px;font-weight:bold;}</style></head><body><h3>👻 Snap3DS • Cloud 24/24</h3><div class="card"><img id="scr" src="/screen_debug" onclick="clk(event)"><form onsubmit="snd(event)" style="margin-top:8px;"><input id="tx" placeholder="Identifiant ou mot de passe"><button type="submit">Valider</button></form><p><button style="background:#0FADFF;color:#fff;" onclick="raf()">Actualiser</button> <button style="background:#F23C57;color:#fff;" onclick="fetch('/remote_reload').then(raf)">Page Login</button></p></div><script>function raf(){document.getElementById('scr').src='/screen_debug?t='+Date.now();}setInterval(raf,4500);function clk(e){const r=e.target.getBoundingClientRect();fetch('/remote_click?x='+Math.round((e.clientX-r.left)/r.width*1024)+'&y='+Math.round((e.clientY-r.top)/r.height*680)).then(()=>setTimeout(raf,600));}function snd(e){e.preventDefault();const f=new FormData();f.append('txt',document.getElementById('tx').value);fetch('/remote_type',{method:'POST',body:f}).then(()=>{document.getElementById('tx').value='';setTimeout(raf,800);});}</script></body></html>'''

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
