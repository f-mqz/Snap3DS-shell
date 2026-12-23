import os, gc, json, time, threading, unicodedata, textwrap
from io import BytesIO
from flask import Flask, request, jsonify
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

app = Flask(__name__)
pw_inst, browser_snap, page_snap, context_snap = None, None, None, None
contacts_data, action_en_cours, map_bytes_3ds = [], None, None
chat_ouvert_id, est_connecte = -1, False
dernier_chat_texte = "  Appuie sur [A] pour ouvrir la discussion."
etat_login = "Pret (35 Mo RAM) - Entrez vos ID"

P = "ht" + "tps://"
SNAP_WEB = P + "web" + "." + "snapchat" + "." + "com"
SNAP_LOGIN = P + "accounts" + "." + "snapchat" + "." + "com/accounts/login?continue=" + SNAP_WEB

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

def demarrer_navigateur():
    global pw_inst, browser_snap, context_snap, page_snap
    if page_snap is not None:
        return
    gc.collect()
    pw_inst = sync_playwright().start()
    browser_snap = pw_inst.chromium.launch(
        headless=True,
        args=[
            "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu",
            "--disable-software-rasterizer", "--disable-webgl", "--disable-3d-apis",
            "--no-zygote", "--single-process", "--renderer-process-limit=1",
            "--disable-blink-features=AutomationControlled",
            "--blink-settings=imagesEnabled=false",
            "--js-flags=--max-old-space-size=96",
            "--disk-cache-size=1", "--media-cache-size=1",
            "--disable-extensions", "--disable-background-networking",
            "--disable-sync", "--disable-translate", "--no-first-run",
            "--mute-audio", "--disable-notifications"
        ]
    )
    context_snap = browser_snap.new_context(
        viewport={"width": 640, "height": 480},
        device_scale_factor=1,
        reduced_motion="reduce",
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    context_snap.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    context_snap.route("**/*", lambda r: r.abort() if r.request.resource_type in ["image", "media", "font", "other"] else r.continue_())
    page_snap = context_snap.new_page()

def fermer_navigateur():
    global pw_inst, browser_snap, context_snap, page_snap, est_connecte
    try:
        if browser_snap: browser_snap.close()
        if pw_inst: pw_inst.stop()
    except Exception:
        pass
    pw_inst, browser_snap, context_snap, page_snap = None, None, None, None
    est_connecte = False
    gc.collect()

def lire_msgs():
    global page_snap
    if not page_snap: return dernier_chat_texte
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
                if (r.left >= minX && r.top > 60 && r.bottom < 540 && r.width > 0 && !igp.some(i => t.toLowerCase().includes(i.toLowerCase()))) {
                    const st = window.getComputedStyle(n.parentElement);
                    const isA = (t === 'MOI' || (st.textTransform === 'uppercase' && t.length < 25) || (parseInt(st.fontWeight) >= 600 && parseFloat(st.fontSize) <= 13 && t.length < 25));
                    const val = isA ? '@AUTEUR:' + t : t;
                    if (m[m.length - 1] !== val) m.push(val);
                }
            }
        }
        return m.slice(-30);
    }''')
    lignes = []
    for x in msgs:
        if x.startswith("@AUTEUR:"):
            a = nettoyer(x[8:])
            if a: lignes.append(f"[{a}]")
        else:
            p = nettoyer(x)
            if p: lignes.extend("  " + l for l in textwrap.wrap(p, width=35))
    return "\n".join(lignes[-40:]) if lignes else "  Aucun message texte recent."

def worker():
    global page_snap, context_snap, contacts_data, action_en_cours, chat_ouvert_id, dernier_chat_texte, est_connecte, map_bytes_3ds, etat_login
    os.makedirs("./uploads", exist_ok=True)
    if os.path.exists("./session_snap.json"):
        action_en_cours = {"type": "load_session"}
    while True:
        try:
            if action_en_cours is not None:
                act = action_en_cours
                action_en_cours = None
                if act["type"] == "login":
                    etat_login = "Demarrage moteur leger..."
                    demarrer_navigateur()
                    u_val, p_val = act.get("user", ""), act.get("pass", "")
                    act["user"], act["pass"] = "", ""
                    etat_login = "Ouverture Snapchat..."
                    page_snap.goto(SNAP_LOGIN, timeout=45000)
                    time.sleep(2.0)
                    for btxt in ["Accepter tout", "Accept All", "Accepter", "Accept"]:
                        try:
                            ck = page_snap.locator(f"button:has-text('{btxt}')").first
                            if ck.count() > 0 and ck.is_visible(): ck.click(); time.sleep(0.8)
                        except Exception: pass
                    u_in = page_snap.locator("input[name='username'], input[name='accountIdentifier'], input[type='text'], input[type='email']").first
                    if u_in.count() > 0:
                        etat_login = "Saisie identifiant..."
                        u_in.fill(u_val)
                        u_val = ""
                        time.sleep(0.4)
                        page_snap.keyboard.press("Enter")
                        time.sleep(2.5)
                    p_in = page_snap.locator("input[type='password']").first
                    if p_in.count() > 0:
                        etat_login = "Saisie mot de passe..."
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
                    for _ in range(3):
                        for pop_txt in ["Continuer", "Continue", "Plus tard", "Later", "Pas maintenant", "Not now", "Compris", "Got it", "Fermer", "Close", "OK"]:
                            try:
                                pb = page_snap.locator(f"button:has-text('{pop_txt}')").first
                                if pb.count() > 0 and pb.is_visible():
                                    pb.click()
                                    time.sleep(1.0)
                            except Exception:
                                pass
                    time.sleep(2.0)
                    has_login_form = (page_snap.locator("input[type='password'], input[name='username']").count() > 0)
                    on_web = ("https://snapchat.com" in page_snap.url and not has_login_form)
                    if page_snap.locator('[role="listitem"]').count() > 0 or on_web:
                        est_connecte = True
                        etat_login = "Connecte !"
                        try: context_snap.storage_state(path="./session_snap.json")
                        except Exception: pass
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
                            etat_login = f"Snap: {titre or corps[:34]}"
                elif act["type"] == "code_2fa":
                    if page_snap:
                        etat_login = "Verification du code..."
                        c_in = page_snap.locator("input[type='text'], input[type='tel'], input[type='number']").first
                        if c_in.count() > 0:
                            c_in.fill(act["code"])
                            time.sleep(0.4)
                            page_snap.keyboard.press("Enter")
                            time.sleep(4.0)
                        if "https://snapchat.com" not in page_snap.url:
                            try: page_snap.goto(SNAP_WEB, timeout=25000); time.sleep(2.5)
                            except Exception: pass
                        if page_snap.locator('[role="listitem"]').count() > 0:
                            est_connecte = True
                            etat_login = "Connecte !"
                        else:
                            etat_login = "Code invalide ou expire"
                elif act["type"] == "load_session" and os.path.exists("./session_snap.json"):
                    etat_login = "Chargement session..."
                    demarrer_navigateur()
                    with open("./session_snap.json", "r", encoding="utf-8") as sf:
                        st = json.load(sf)
                    if "cookies" in st: context_snap.add_cookies(st["cookies"])
                    page_snap.goto(SNAP_WEB, timeout=45000)
                    time.sleep(3.0)
                    if page_snap.locator('[role="listitem"]').count() > 0:
                        est_connecte = True
                        etat_login = "Connecte !"
                elif act["type"] == "logout":
                    if os.path.exists("./session_snap.json"): os.remove("./session_snap.json")
                    fermer_navigateur()
                    etat_login = "Deconnecte (RAM liberee)"
                elif est_connecte and page_snap:
                    if act["type"] == "map":
                        mb = page_snap.locator('[aria-label*="Carte" i], [aria-label*="Map" i]').first
                        if mb.count() > 0: mb.click()
                        time.sleep(2.0)
                        shot = page_snap.screenshot(clip={"x": 200, "y": 40, "width": 580, "height": 480})
                        map_bytes_3ds = img_3ds(Image.open(BytesIO(shot)), 200, 140)
                        cb = page_snap.locator('[aria-label*="Chat" i]').first
                        if cb.count() > 0: cb.click()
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
            elif est_connecte and page_snap:
                if chat_ouvert_id >= 0: dernier_chat_texte = lire_msgs()
                items = page_snap.evaluate('''() => {
                    const res = [], vus = new Set();
                    document.querySelectorAll('[role="listitem"], [role="button"]').forEach(el => {
                        const r = el.getBoundingClientRect();
                        if (r.left < 320 && r.width > 120 && r.top > 70 && r.top < 530 && r.height > 32 && r.height < 95) {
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
            gc.collect()
        except Exception as e:
            print("[SNAP3DS ERR]", e, flush=True)
        time.sleep(0.8)

@app.route("/")
def home(): return "Snap3DS Ultra-Light OK"

@app.route("/auth_status")
def auth_status(): return "1" if est_connecte else "0"

@app.route("/login_status")
def login_status(): return etat_login

@app.route("/login", methods=["GET", "POST"])
def login_3ds():
    global action_en_cours, etat_login
    u, pw = "", ""
    raw = request.get_data(as_text=True) or ""
    if "\n" in raw: u, pw = raw.split("\n", 1)
    elif "|" in raw: u, pw = raw.split("|", 1)
    if not u or not pw: u, pw = request.args.get("u", ""), request.args.get("p", "")
    u, pw = u.strip(), pw.strip()
    if u and pw:
        etat_login = "Identifiants recus..."
        action_en_cours = {"type": "login", "user": u, "pass": pw}
        return "OK", 200
    return "ERR", 400

@app.route("/verify_code", methods=["GET", "POST"])
def verify_code():
    global action_en_cours, etat_login
    cd = (request.get_data(as_text=True) or request.args.get("c", "")).strip()
    if cd:
        etat_login = "Validation du code..."
        action_en_cours = {"type": "code_2fa", "code": cd}
        return "OK", 200
    return "ERR", 400

@app.route("/import_session", methods=["POST"])
def import_session():
    global action_en_cours, etat_login
    with open("./session_snap.json", "w", encoding="utf-8") as f:
        f.write(request.get_data(as_text=True))
    etat_login = "Session importee..."
    action_en_cours = {"type": "load_session"}
    return "SESSION_OK"

@app.route("/amis")
def get_amis(): return "\n".join(f"{c['statut']}|{c['nom']}|{c['sub']}" for c in contacts_data)

@app.route("/ouvrir")
def ouvrir():
    global action_en_cours
    action_en_cours = {"type": "ouvrir", "id": int(request.args.get("id", "0"))}
    time.sleep(1.1)
    return dernier_chat_texte

@app.route("/chat_live")
def chat_live(): return dernier_chat_texte

@app.route("/envoyer", methods=["POST"])
def envoyer():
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

@app.route("/map_img")
def map_img():
    global action_en_cours
    action_en_cours = {"type": "map"}
    time.sleep(2.5)
    return map_bytes_3ds if map_bytes_3ds else b"\x00" * (200 * 140 * 3)

@app.route("/logout")
def logout():
    global action_en_cours
    action_en_cours = {"type": "logout"}
    return "OK"

threading.Thread(target=worker, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
