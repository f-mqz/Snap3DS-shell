import os, json, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response
from PIL import Image
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap = None
context_snap = None
contacts_data = []
action_en_cours = None
chat_ouvert_id = -1
est_connecte = False
map_bytes_3ds = None
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."
statut_login = "En attente de connexion..."
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", "https://" + "snap3ds-shell" + ".onrender.com")

def nettoyer_lettres(txt, fallback=""):
    if not txt: return fallback
    nfkd = unicodedata.normalize('NFKD', txt)
    propre = "".join(ch for ch in nfkd.encode('ascii', 'ignore').decode('ascii') if 32 <= ord(ch) <= 126)
    res = " ".join(propre.split())
    return res if len(res) > 0 else fallback

def image_vers_3ds(img_pil, w, h):
    img = img_pil.convert("RGB").resize((w, h))
    r, g, b = img.split()
    return Image.merge("RGB", (b, g, r)).rotate(-90, expand=True).tobytes()

def lire_messages_actuels():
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
            a = nettoyer_lettres(x[8:])
            if a: lignes.append(f"[{a}]")
        else:
            p = nettoyer_lettres(x)
            if p: lignes.extend("  " + l for l in textwrap.wrap(p, width=35))
    return "\n".join(lignes[-50:]) if lignes else "  Aucun message texte recent."

def lancer_snapchat():
    global page_snap, context_snap, contacts_data, action_en_cours, chat_ouvert_id, dernier_chat_texte, est_connecte, map_bytes_3ds
    with sync_playwright() as p:
        context_snap = p.chromium.launch_persistent_context(
            user_data_dir="./session_snap",
            headless=("RENDER" in os.environ),
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        page_snap = context_snap.pages[0]
        page_snap.goto("https://snapchat.com")
        while True:
            try:
                est_connecte = (page_snap.locator('[role="listitem"]').count() > 0)
                if est_connecte:
                    if action_en_cours is not None:
                        act = action_en_cours
                        action_en_cours = None
                        if act["type"] == "capture_map":
                            shot = page_snap.screenshot(clip={"x": 360, "y": 80, "width": 880, "height": 680})
                            map_bytes_3ds = image_vers_3ds(Image.open(BytesIO(shot)), 200, 140)
                        elif act["type"] == "logout":
                            context_snap.clear_cookies()
                            page_snap.goto("https://snapchat.com")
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
                            dernier_chat_texte = lire_messages_actuels()
                    else:
                        if chat_ouvert_id >= 0: dernier_chat_texte = lire_messages_actuels()
                        items = page_snap.evaluate('''() => {
                            const res = [], vus = new Set();
                            document.querySelectorAll('[role="listitem"], [role="button"]').forEach(el => {
                                const r = el.getBoundingClientRect();
                                if (r.left < 360 && r.width > 150 && r.top > 130 && r.top < 780 && r.height > 38 && r.height < 95) {
                                    const txt = el.innerText || '';
                                    const l = txt.split('\\n').map(s => s.trim()).filter(s => s.length > 0 && s !== 'Rechercher');
                                    if (l.length > 0 && !vus.has(Math.round(r.top / 10))) {
                                        vus.add(Math.round(r.top / 10));
                                        res.push({ nom: l[0], nonLu: /nouveau|recu/i.test(txt) ? 1 : 0, x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) });
                                    }
                                }
                            });
                            return res.slice(0, 7);
                        }''')
                        if items:
                            for i, it in enumerate(items): it['nom'] = nettoyer_lettres(it['nom'], f"Ami {i+1}")[:20]
                            contacts_data = items
            except Exception:
                pass
            time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Cloud Actif !"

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
    if page_snap:
        return Response(page_snap.screenshot(), mimetype="image/png")
    return "Pas pret", 503

@app.route("/map_img")
def get_map_img():
    global action_en_cours
    action_en_cours = {"type": "capture_map"}
    time.sleep(0.8)
    return Response(map_bytes_3ds, mimetype="application/octet-stream") if map_bytes_3ds else ("Err", 404)

@app.route("/logout")
def do_logout():
    global action_en_cours
    action_en_cours = {"type": "logout"}
    time.sleep(1.0)
    return "OK"

@app.route("/connect_tel")
def connect_tel():
    return '''<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
    <body style="background:#FFFC00;font-family:sans-serif;text-align:center;padding:20px;">
    <h2>Snap3DS - Connexion</h2>
    <p><b>Methode 1 (Recommandee - Sans blocage) :</b><br>Colle tes cookies exportes depuis Snapchat Web (extension Cookie-Editor sur Chrome/Edge) :</p>
    <form action="/do_cookies" method="POST">
    <textarea name="cookies" rows="4" placeholder='[{"name":"sc-a-session",...}]' style="width:90%;border-radius:10px;padding:8px;"></textarea><br>
    <button type="submit" style="background:#000;color:#FFFC00;padding:12px 24px;border-radius:20px;margin-top:8px;font-weight:bold;">Connecter via Cookies</button>
    </form>
    <hr style="margin:20px 0;">
    <p><b>Methode 2 (Identifiants) :</b></p>
    <form action="/do_login" method="POST">
    <input name="user" placeholder="Pseudo ou Email" style="padding:10px;width:85%;margin:5px;"><br>
    <input name="pwd" type="password" placeholder="Mot de passe" style="padding:10px;width:85%;margin:5px;"><br>
    <button type="submit" style="background:#0FADFF;color:#fff;border:none;padding:12px 24px;border-radius:20px;margin-top:8px;font-weight:bold;">Tester Connexion Directe</button>
    </form>
    <p style="margin-top:15px;"><a href="/screen_debug" target="_blank">Voir ce que voit le serveur (Capture)</a></p>
    </body></html>'''

@app.route("/do_cookies", methods=["POST"])
def do_cookies():
    global context_snap, page_snap
    raw = request.form.get("cookies", "").strip()
    if context_snap and raw:
        try:
            ck_list = json.loads(raw)
            clean_ck = []
            for c in ck_list:
                item = {"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/")}
                if "secure" in c: item["secure"] = bool(c["secure"])
                clean_ck.append(item)
Utilisez le code avec précaution.
context_snap.add_cookies(clean_ck)
page_snap.goto("snapchat.com")
return "Cookies injectes ! Regarde l'ecran de ta 2DS dans 5 secondes."
except Exception as e:
return f"Erreur format JSON : {e}"
return "Aucun cookie recu."
@app.route("/do_login", methods=["POST"])
def do_login():
global page_snap
u, p = request.form.get("user", ""), request.form.get("pwd", "")
if page_snap and u and p:
try:
page_snap.goto("snapchat.com")
time.sleep(2)
page_snap.locator('input[name="accountIdentifier"], input[type="text"]').first.fill(u)
page_snap.keyboard.press("Enter")
time.sleep(2)
page_snap.locator('input[type="password"]').first.fill(p)
page_snap.keyboard.press("Enter")
except Exception:
pass
return "Identifiants envoyes ! Clique ici pour voir l'ecran du serveur (captcha ou validation)."
@app.route("/amis")
def get_amis(): return "\n".join([f"{c['nonLu']}|{c['nom']}" for c in contacts_data]) if contacts_data else "0|Chargement..."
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
threading.Thread(target=lancer_snapchat, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
