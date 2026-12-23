import os, time, threading, unicodedata, textwrap, qrcode
from io import BytesIO
from flask import Flask, request, Response
from PIL import Image
from playwright.sync_api import sync_playwright

app = Flask(__name__)
page_snap = None
contacts_data = []
action_en_cours = None
chat_ouvert_id = -1
est_connecte = False
map_bytes_3ds = None
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."
PUBLIC_URL = "https://onrender.com"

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
        const ignoresExact = ['Ouvert', 'Remis', 'Recu', 'Envoye', 'Nouveau Snap', 'Snap', 'Rejouer', 'Appuyer pour voir', 'Appuyer pour charger'];
        const ignoresPartiel = ['appareil photo', 'Envoyer un chat', 'Fermer', 'Appuyez', 'Cliquez', 'Enregistrer', 'Appel', 'Video', 'Audio', 'Profil', 'SNAPCHAT POUR LE WEB', 'A CREE LE GROUPE', 'VOTRE MESSAGE'];
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
        let node;
        while (node = walker.nextNode()) {
            const t = (node.nodeValue || '').trim();
            if (/^\\d{1,2}:\\d{2}$/.test(t)) continue;
            if (ignoresExact.some(ex => t.toLowerCase() === ex.toLowerCase())) continue;
            if (t.length > 0 && t.length < 500) {
                const el = node.parentElement;
                if (el) {
                    const r = el.getBoundingClientRect();
                    if (r.left >= minX && r.top > 85 && r.bottom < 665 && r.width > 0 && r.height > 0) {
                        if (!ignoresPartiel.some(ig => t.toLowerCase().includes(ig.toLowerCase()))) {
                            const st = window.getComputedStyle(el);
                            const estAuteur = (t === 'MOI' || (st.textTransform === 'uppercase' && t.length < 25) || (parseInt(st.fontWeight) >= 600 && parseFloat(st.fontSize) <= 13 && t.length < 25));
                            const val = estAuteur ? '@AUTEUR:' + t : t;
                            if (m[m.length - 1] !== val) m.push(val);
                        }
                    }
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
    global page_snap, contacts_data, action_en_cours, chat_ouvert_id, dernier_chat_texte, est_connecte, map_bytes_3ds
    with sync_playwright() as p:
        is_cloud = "RENDER" in os.environ
        browser = p.chromium.launch_persistent_context(user_data_dir="./session_snap", headless=is_cloud, viewport={"width": 1280, "height": 800})
        page_snap = browser.pages[0]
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
                            page_snap.context.clear_cookies()
                            page_snap.goto("https://snapchat.com")
                            est_connecte = False
                        else:
                            idx = act["id"]
                            if idx < len(contacts_data):
                                c = contacts_data[idx]
                                est_reduite = page_snap.evaluate('''() => { const inp = document.querySelector('[role="textbox"], [contenteditable="true"], textarea'); return inp ? inp.getBoundingClientRect().left < 250 : false; }''')
                                if est_reduite and chat_ouvert_id != idx:
                                    page_snap.mouse.click(25, 175)
                                    time.sleep(0.5)
                                if chat_ouvert_id != idx:
                                    page_snap.mouse.click(c['x'], c['y'])
                                    chat_ouvert_id = idx
                                    time.sleep(0.9)
                                if act["type"] == "envoyer":
                                    zone = page_snap.locator('[role="textbox"], [contenteditable="true"], textarea').last
                                    if zone.count() > 0: zone.click(force=True)
                                    else: page_snap.mouse.click(500, 765)
                                    time.sleep(0.2)
                                    page_snap.keyboard.type(act["msg"], delay=15)
                                    time.sleep(0.2)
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
                                    const fullTxt = el.innerText || '';
                                    const lignes = fullTxt.split('\\n').map(s => s.trim()).filter(s => s.length > 0 && s !== 'Rechercher');
                                    if (lignes.length > 0) {
                                        const cle = Math.round(r.top / 10);
                                        if (!vus.has(cle)) {
                                            vus.add(cle);
                                            res.push({ nom: lignes[0], nonLu: /nouveau|recu/i.test(fullTxt) ? 1 : 0, x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) });
                                        }
                                    }
                                }
                            });
                            return res.slice(0, 7);
                        }''')
                        if items and len(items) > 0:
                            for i, it in enumerate(items): it['nom'] = nettoyer_lettres(it['nom'], f"Ami {i+1}")[:20]
                            contacts_data = items
            except Exception:
                pass
            time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Cloud Server Actif 24/24 !"

@app.route("/auth_status")
def auth_status(): return "1" if est_connecte else "0"

@app.route("/qr_grid")
def qr_grid():
    qr = qrcode.QRCode(border=1)
    qr.add_data(PUBLIC_URL + "/connect_tel")
    qr.make(fit=True)
    mat = qr.get_matrix()
    size = len(mat)
    rows = ["".join("1" if cell else "0" for cell in row) for row in mat]
    return f"{size}\n" + "\n".join(rows)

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
    return '<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="background:#FFFC00;font-family:sans-serif;text-align:center;padding:30px;"><h2>Snap3DS - Connexion</h2><p>Connecte ton compte Snapchat pour le lier a ta 2DS :</p><form action="/do_login" method="POST"><input name="user" placeholder="Pseudo ou Email" style="padding:12px;width:85%;margin:6px;border-radius:10px;border:1px solid #ccc;"><br><input name="pwd" type="password" placeholder="Mot de passe" style="padding:12px;width:85%;margin:6px;border-radius:10px;border:1px solid #ccc;"><br><button type="submit" style="background:#000;color:#FFFC00;border:none;padding:14px 28px;border-radius:25px;margin-top:12px;font-weight:bold;font-size:16px;">Connecter ma 2DS</button></form></body></html>'

@app.route("/do_login", methods=["POST"])
def do_login():
    global page_snap
    u = request.form.get("user", "")
    p = request.form.get("pwd", "")
    if page_snap and u and p:
        try:
            page_snap.goto("https://snapchat.com")
            time.sleep(2)
            page_snap.locator('input[name="accountIdentifier"], input[type="text"]').first.fill(u)
            page_snap.keyboard.press("Enter")
Utilisez le code avec précaution.
time.sleep(2)
page_snap.locator('input[type="password"]').first.fill(p)
page_snap.keyboard.press("Enter")
except Exception:
pass
return "Identifiants envoyes ! Valide la notification sur ton telephone si demandee, puis regarde ta 2DS."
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

3. Clique sur **Commit changes** sur GitHub : Render redéploiera automatiquement en 2 minutes.

---

### Étape 2 : Mettre à jour l'affichage du QR Code sur ta Old 2DS (`MSYS2`)
Copie-colle cette commande unique dans **MSYS2** pour que ta Old 2DS lise la grille `/qr_grid` et dessine un **vrai QR Code net pixel par pixel** (avec le lien complet **`https://snap3ds-shell.onrender.com`**) :

```bash
python -c '
p = "/c/devkitPro/projets/Snap3DS/source/main.c"
s = open(p, "r").read()
s = s.replace("#define SERVEUR_URL \"https://onrender.com\"", "#define SERVEUR_URL \"https://snap3ds-shell.onrender.com\"")
s = s.replace("#define QR_SIZE (160 * 160 * 3)", "#define QR_SIZE 4096")
s = s.replace("SERVEUR_URL \"/qr_login\", NULL, qrData, QR_SIZE, &read) && read == QR_SIZE", "SERVEUR_URL \"/qr_grid\", NULL, qrData, QR_SIZE - 1, &read) && read > 100")
old_draw = """                for (int py = 0; py < 160; py += 2) {
                    for (int px = 0; px < 160; px += 2) {
                        int idx = (px * 160 + py) * 3;
                        if (qrData[idx] < 128) C2D_DrawRectSolid(80 + px, 42 + py, 0.5f, 2, 2, colBlack);
                    }
                }"""
new_draw = """                char qcopy[4096]; memcpy(qcopy, qrData, QR_SIZE);
                char* ql = strtok(qcopy, "\\n");
                int qsize = ql ? atoi(ql) : 0;
                if (qsize > 10 && qsize < 60) {
                    float cell = 168.0f / (float)qsize;
                    float ox = 160.0f - (qsize * cell) / 2.0f;
                    float oy = 130.0f - (qsize * cell) / 2.0f;
                    for (int r = 0; r < qsize; r++) {
                        ql = strtok(NULL, "\\n");
                        if (!ql) break;
                        for (int c = 0; c < qsize && ql[c]; c++) {
                            if (ql[c] == \x271\x27) C2D_DrawRectSolid(ox + c * cell, oy + r * cell, 0.5f, cell + 0.5f, cell + 0.5f, colBlack);
                        }
                    }
                }"""
s = s.replace(old_draw, new_draw)
open(p, "w").write(s)
' && cd /c/devkitPro/projets/Snap3DS && make
