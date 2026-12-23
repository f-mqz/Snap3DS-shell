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
H = "https://"
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", H + "snap3ds-shell" + ".onrender.com")
SNAP_WEB = H + "https://snapchat.com"
SNAP_LOGIN = H + "https://snapchat.com" + SNAP_WEB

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
    os.makedirs("./uploads", exist_ok=True)
    with sync_playwright() as p:
        context_snap = p.chromium.launch_persistent_context(
            user_data_dir="./session_snap",
            headless=("RENDER" in os.environ),
            viewport={"width": 1280, "height": 800},
            permissions=["camera", "microphone", "geolocation"],
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        page_snap = context_snap.pages[0]
        page_snap.goto(SNAP_WEB)
        while True:
            try:
                est_connecte = (page_snap.locator('[role="listitem"]').count() > 0)
                if est_connecte:
                    if action_en_cours is not None:
                        act = action_en_cours
                        action_en_cours = None
                        if act["type"] == "capture_map":
                            # Clique sur l'icone Carte (en bas a gauche de la barre laterale Snapchat Web)
                            map_btn = page_snap.locator('[aria-label*="Carte" i], [aria-label*="Map" i]').first
                            if map_btn.count() > 0: map_btn.click()
                            else: page_snap.mouse.click(65, 765)
                            time.sleep(2.0)
                            shot = page_snap.screenshot(clip={"x": 360, "y": 60, "width": 900, "height": 700})
                            map_bytes_3ds = image_vers_3ds(Image.open(BytesIO(shot)), 200, 140)
                            # Revient sur l'onglet Chat
                            chat_btn = page_snap.locator('[aria-label*="Chat" i]').first
                            if chat_btn.count() > 0: chat_btn.click()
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
                            elif act["type"] == "call_video":
                                btn = page_snap.locator('[aria-label*="Vid" i]').first
                                if btn.count() > 0: btn.click()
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
                                        let st = 0;
                                        if (/nouveau snap/i.test(txt)) st = 1;
                                        else if (/nouveau|recu/i.test(txt)) st = 2;
                                        res.push({ nom: l[0], statut: st, sub: l[1] || 'Appuie pour discuter', x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) });
                                    }
                                }
                            });
                            return res.slice(0, 7);
                        }''')
                        if items:
                            for i, it in enumerate(items):
                                it['nom'] = nettoyer_lettres(it['nom'], f"Ami {i+1}")[:18]
                                it['sub'] = nettoyer_lettres(it['sub'], "Appuie pour lire")[:24]
                            contacts_data = items
            except Exception:
                pass
            time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Cloud v4.0 Actif !"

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
    if page_snap: return Response(page_snap.screenshot(), mimetype="image/png")
    return "Pas pret", 503

@app.route("/map_img")
def get_map_img():
    global action_en_cours
    action_en_cours = {"type": "capture_map"}
    time.sleep(2.5)
    return Response(map_bytes_3ds, mimetype="application/octet-stream") if map_bytes_3ds else ("Err", 404)

@app.route("/logout")
def do_logout():
    global action_en_cours
    action_en_cours = {"type": "logout"}
Utilisez le code avec précaution.
time.sleep(1.0)
return "OK"
@app.route("/connect_tel")
def connect_tel():
return 'Snap3DS - ConnexionMethode 1 (Cookies Cookie-Editor) :
Connecter via CookiesMethode 2 (Identifiants) :

Tester ConnexionVoir ecran serveur'
@app.route("/do_cookies", methods=["POST"])
def do_cookies():
global context_snap, page_snap
raw = request.form.get("cookies", "").strip()
if context_snap and raw:
try:
ck_list = json.loads(raw)
clean_ck = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/"), "secure": bool(c.get("secure", True))} for c in ck_list]
context_snap.add_cookies(clean_ck)
page_snap.goto(SNAP_WEB)
return "Cookies injectes ! Regarde ta 2DS."
except Exception as e:
return f"Erreur JSON : {e}"
return "Aucun cookie."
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
return "Identifiants envoyes ! Regarde /screen_debug."
@app.route("/amis")
def get_amis(): return "\n".join([f"{c['statut']}|{c['nom']}|{c['sub']}" for c in contacts_data]) if contacts_data else "0|Chargement...|Connexion en cours"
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
idx = int(request.args.get("id", "0"))
fname = nettoyer_lettres(request.args.get("name", "snap.bin"), "snap.bin")
path = os.path.join("./uploads", f"{int(time.time())}_{fname}")
with open(path, "wb") as f: f.write(request.data)
action_en_cours = {"type": "upload", "id": idx, "filepath": os.path.abspath(path)}
time.sleep(1.8)
return "OK"
@app.route("/call")
def trigger_call():
global action_en_cours
action_en_cours = {"type": "call_" + request.args.get("mode", "audio"), "id": int(request.args.get("id", "0"))}
time.sleep(1.0)
return "OK"
threading.Thread(target=lancer_snapchat, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
