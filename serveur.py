cat << 'EOF' > /c/Users/flori/Downloads/serveur.py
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
        context_snap = p.chromium.launch_persistent_context(user_data_dir="./session_snap", headless=("RENDER" in os.environ), viewport={"width": 1280, "height": 800}, permissions=["camera", "microphone", "geolocation"])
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
                            elif act["type"] == "call_video":
                                btn = page_snap.locator('[aria-label*="Vid" i]').first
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
def home(): return "Snap3DS Cloud v4.0 OK"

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
Utilisez le code avec précaution.
return 'Snap3DS
Connecter via Cookies

Connexion DirecteCapture serveur'
@app.route("/do_cookies", methods=["POST"])
def do_cookies():
global context_snap, page_snap
raw = request.form.get("cookies", "").strip()
if context_snap and raw:
try:
ck = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".snapchat.com"), "path": c.get("path", "/"), "secure": bool(c.get("secure", True))} for c in json.loads(raw)]
context_snap.add_cookies(ck)
page_snap.goto(SNAP_WEB)
return "Cookies injectes ! Regarde ta 2DS."
except Exception as e:
return f"Erreur : {e}"
return "Vide."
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
return "Envoye ! Voir /screen_debug"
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
EOF
explorer.exe "C:\Users\flori\Downloads"

---

### Étape 2 : Compiler le code C de la Old 2DS sans erreur de tableau (`MSYS2`)
Copie-colle ce second bloc dans **MSYS2** (toutes les tailles de tableaux C sont protégées par `calloc`/`malloc` pour qu'aucun crochet ne puisse disparaître) :

```bash
cat << 'EOF' > /c/devkitPro/projets/Snap3DS/source/main.c
#include <malloc.h>
#include <3ds.h>
#include <citro2d.h>
#include <curl/curl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>
#include <math.h>

#define SERVEUR_URL "https://" "snap3ds-shell" ".onrender.com"
#define MAX_AMIS 7
#define QR_SIZE 4096
#define MAP_SIZE (200 * 140 * 3)
#define MAX_FILES 32

typedef struct { char* nom; char* sub; int statut; } Contact;
Contact* amis = NULL;
char* chatBuffer = NULL;
int nb_amis = 0, selection = 0, chatActif = -1, scrollOffset = 0, frameCounter = 0;
int ongletActif = 1, modeBas = 0;
float animTabPos = 1.0f, avatarAngle = 0.0f;
bool estConnecte = false, qrCharge = false, mapChargee = false;
char* statutServeur = NULL;
char* infoAction = NULL;
u8* qrData = NULL;
u8* mapData = NULL;
C2D_TextBuf g_staticBuf;
u32* socBuffer = NULL;

char** sdFiles = NULL;
int sdCount = 0, sdSel = 0;
u8* micBuf = NULL;
u32 micPos = 0;
bool micRecording = false;

typedef struct { u8* data; size_t size; size_t max; } CurlBuf;

size_t writeCallback(void* contents, size_t size, size_t nmemb, void* userp) {
    size_t realsize = size * nmemb;
    CurlBuf* mem = (CurlBuf*)userp;
    if (mem->data != NULL && mem->size < mem->max) {
        size_t toCopy = (mem->size + realsize > mem->max) ? (mem->max - mem->size) : realsize;
        memcpy(mem->data + mem->size, contents, toCopy);
        mem->size += toCopy;
    }
    return realsize;
}

bool requeteHttpBin(bool isPost, const char* url, const u8* postData, size_t postLen, u8* outBuffer, size_t maxSize, u32* outRead) {
    CURL* curl = curl_easy_init();
    if (!curl) return false;
    CurlBuf chunk = { outBuffer, 0, maxSize };
    if (outBuffer != NULL) memset(outBuffer, 0, maxSize);
    curl_easy_setopt(curl, CURLOPT_URL, url);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 15L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, writeCallback);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, (void*)&chunk);
    if (isPost && postData != NULL) {
        curl_easy_setopt(curl, CURLOPT_POST, 1L);
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, postData);
        curl_easy_setopt(curl, CURLOPT_POSTFIELDSIZE, (long)postLen);
    }
    CURLcode res = curl_easy_perform(curl);
    long http_code = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &http_code);
    curl_easy_cleanup(curl);
    if (res == CURLE_OK && http_code == 200) {
        if (outRead) *outRead = (u32)chunk.size;
        return true;
    }
    return false;
}

void envoyerNotificationLED(const char* titre, const char* message) {
    u16* t16 = (u16*)calloc(32, sizeof(u16));
    u16* m16 = (u16*)calloc(128, sizeof(u16));
    utf8_to_utf16(t16, (const uint8_t*)titre, 31);
    utf8_to_utf16(m16, (const uint8_t*)message, 127);
    NEWS_AddNotification(t16, strlen(titre), m16, strlen(message), NULL, 0, false);
    free(t16); free(m16);
}

void scannerCarteSD() {
    sdCount = 0; sdSel = 0;
    const char* dirs[] = { "sdmc:/DCIM/100NIN03", "sdmc:/DCIM", "sdmc:/" };
    for (int d = 0; d < 3 && sdCount == 0; d++) {
        DIR* dir = opendir(dirs[d]);
        if (dir) {
            struct dirent* ent;
            while ((ent = readdir(dir)) != NULL && sdCount < MAX_FILES) {
                if (ent->d_name[0] == '.') continue;
                char* ext = strrchr(ent->d_name, '.');
                if (ext && (strcasecmp(ext, ".jpg") == 0 || strcasecmp(ext, ".png") == 0 || strcasecmp(ext, ".mp4") == 0 || strcasecmp(ext, ".mpo") == 0)) {
                    snprintf(sdFiles[sdCount++], 128, "%s/%s", dirs[d], ent->d_name);
                }
            }
            closedir(dir);
        }
    }
}

void uploaderFichierSD(int idxAmi, const char* fullPath) {
    FILE* f = fopen(fullPath, "rb");
    if (!f) { strcpy(infoAction, "Erreur lecture SD"); return; }
    fseek(f, 0, SEEK_END);
    long fsize = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (fsize <= 0 || fsize > 4 * 1024 * 1024) { fclose(f); strcpy(infoAction, "Trop lourd (>4Mo)"); return; }
    u8* data = (u8*)malloc(fsize);
    if (!data) { fclose(f); return; }
    fread(data, 1, fsize, f);
    fclose(f);

    const char* fname = strrchr(fullPath, '/');
    fname = fname ? fname + 1 : fullPath;
    char* url = (char*)calloc(256, 1);
    snprintf(url, 255, SERVEUR_URL "/upload?id=%d&name=%s", idxAmi, fname);
    strcpy(infoAction, "Envoi Snap...");
    if (requeteHttpBin(true, url, data, fsize, NULL, 0, NULL)) strcpy(infoAction, "Snap envoye !");
    else strcpy(infoAction, "Echec envoi");
    free(url); free(data);
}

void envoyerVocalMicro(int idxAmi) {
    if (!micBuf || micPos < 2000) return;
    u32 totalSize = micPos + 44;
    u8* wav = (u8*)malloc(totalSize);
    if (!wav) return;
    memcpy(wav, "RIFF", 4); *(u32*)(wav + 4) = totalSize - 8;
    memcpy(wav + 8, "WAVEfmt ", 8); *(u32*)(wav + 16) = 16;
    *(u16*)(wav + 20) = 1; *(u16*)(wav + 22) = 1; *(u32*)(wav + 24) = 16360;
    *(u32*)(wav + 28) = 32720; *(u16*)(wav + 32) = 2; *(u16*)(wav + 34) = 16;
    memcpy(wav + 36, "data", 4); *(u32*)(wav + 40) = micPos;
    memcpy(wav + 44, micBuf, micPos);

    char* url = (char*)calloc(256, 1);
    snprintf(url, 255, SERVEUR_URL "/upload?id=%d&name=vocal_2ds.wav", idxAmi);
    strcpy(infoAction, "Envoi vocal...");
    if (requeteHttpBin(true, url, wav, totalSize, NULL, 0, NULL)) strcpy(infoAction, "Vocal envoye !");
    else strcpy(infoAction, "Echec vocal");
    free(url); free(wav);
    micPos = 0;
}

void verifierConnexionEtSynchro() {
    u8 authBuf[8] = {0};
    u32 read = 0;
    if (requeteHttpBin(false, SERVEUR_URL "/auth_status", NULL, 0, authBuf, 7, &read)) {
        estConnecte = (authBuf[0] == '1');
        strcpy(statutServeur, "Cloud 24/24 OK");
    } else {
        strcpy(statutServeur, "Reveil serveur (attends 30s)...");
        return;
    }
    if (!estConnecte) {
        if (!qrCharge && qrData != NULL) {
            if (requeteHttpBin(false, SERVEUR_URL "/qr_grid", NULL, 0, qrData, QR_SIZE - 1, &read) && read > 100) qrCharge = true;
        }
        return;
    }
    char* buffer = (char*)calloc(2048, 1);
    if (requeteHttpBin(false, SERVEUR_URL "/amis", NULL, 0, (u8*)buffer, 2047, &read)) {
        int oldStatuts[MAX_AMIS];
        for (int k = 0; k < MAX_AMIS; k++) oldStatuts[k] = amis[k].statut;

        nb_amis = 0;
        char* ligne = strtok(buffer, "\n");
        while (ligne != NULL && nb_amis < MAX_AMIS) {
            int st = (ligne[0] >= '0' && ligne[0] <= '2') ? (ligne[0] - '0') : 0;
            amis[nb_amis].statut = st;
            char* p1 = strchr(ligne, '|');
            if (p1) {
                p1++;
                char* p2 = strchr(p1, '|');
                if (p2) {
                    *p2 = '\0';
                    strncpy(amis[nb_amis].nom, p1, 63);
                    strncpy(amis[nb_amis].sub, p2 + 1, 63);
                } else {
                    strncpy(amis[nb_amis].nom, p1, 63);
                    strcpy(amis[nb_amis].sub, "Appuie pour discuter");
                }
            }
            if (st > 0 && oldStatuts[nb_amis] == 0) {
                envoyerNotificationLED(amis[nb_amis].nom, (st == 1) ? "Nouveau Snap recu !" : "Nouveau Chat recu !");
            }
            nb_amis++;
            ligne = strtok(NULL, "\n");
        }
        if (selection >= nb_amis && nb_amis > 0) selection = nb_amis - 1;
    }
    free(buffer);
    if (ongletActif == 1 && chatActif >= 0) {
        requeteHttpBin(false, SERVEUR_URL "/chat_live", NULL, 0, (u8*)chatBuffer, 3071, &read);
    }
}

void chargerCarte() {
    u32 read = 0;
    strcpy(infoAction, "Chargement Snap Map...");
    if (mapData != NULL && requeteHttpBin(false, SERVEUR_URL "/map_img", NULL, 0, mapData, MAP_SIZE, &read) && read == MAP_SIZE) {
        mapChargee = true;
        strcpy(infoAction, "Snap Map OK");
    }
}

void ouvrirChat(int idx) {
    char* url = (char*)calloc(256, 1);
    u32 read = 0;
    snprintf(url, 255, SERVEUR_URL "/ouvrir?id=%d", idx);
    if (requeteHttpBin(false, url, NULL, 0, (u8*)chatBuffer, 3071, &read)) {
        chatActif = idx; scrollOffset = 0; amis[idx].statut = 0;
    }
    free(url);
}

void envoyerMessage(int idx) {
    SwkbdState swkbd;
    char* texte = (char*)calloc(256, 1);
    swkbdInit(&swkbd, SWKBD_TYPE_NORMAL, 2, 255);
    swkbdSetHintText(&swkbd, "Envoyer un chat...");
    if (swkbdInputText(&swkbd, texte, 255) == SWKBD_BUTTON_RIGHT && strlen(texte) > 0) {
        char* url = (char*)calloc(256, 1);
        snprintf(url, 255, SERVEUR_URL "/envoyer?id=%d", idx);
        if (requeteHttpBin(true, url, (const u8*)texte, strlen(texte), NULL, 0, NULL)) ouvrirChat(idx);
        free(url);
    }
    free(texte);
}

void dessinerTexte(const char* str, float x, float y, float scale, u32 color) {
    C2D_Text text;
    C2D_TextParse(&text, g_staticBuf, str);
    C2D_TextOptimize(&text);
    C2D_DrawText(&text, C2D_WithColor, x, y, 0.5f, scale, scale, color);
}

void dessinerAvatarBitmoji3D(float cx, float cy, int seed, float angle) {
    u32 palettes[5] = { C2D_Color32(15, 173, 255, 255), C2D_Color32(242, 60, 87, 255), C2D_Color32(155, 89, 182, 255), C2D_Color32(46, 204, 113, 255), C2D_Color32(255, 159, 67, 255) };
    u32 colHoodie = palettes[seed % 5], colHoodieDark = C2D_Color32(30, 35, 45, 90);
    u32 colSkin = C2D_Color32(255, 218, 185, 255), colSkinShadow = C2D_Color32(225, 180, 145, 255);
    u32 colHair = (seed % 2 == 0) ? C2D_Color32(45, 30, 20, 255) : C2D_Color32(120, 75, 35, 255);
    u32 colWhite = C2D_Color32(255, 255, 255, 255), colBlack = C2D_Color32(20, 20, 25, 255);
float rotX = sinf(angle) * 7.5f, bobY = cosf(angle * 2.0f) * 2.0f;
C2D_DrawEllipseSolid(cx - 26, cy + 36, 0.4f, 52, 14, C2D_Color32(0, 0, 0, 45));
C2D_DrawEllipseSolid(cx - 22, cy + 34, 0.4f, 44, 10, C2D_Color32(255, 252, 0, 255));
C2D_DrawEllipseSolid(cx - 20, cy + 12 + bobY, 0.5f, 40, 28, colHoodie);
C2D_DrawEllipseSolid(cx - 20 + (rotX > 0 ? 0 : 12), cy + 12 + bobY, 0.5f, 28, 28, colHoodieDark);
C2D_DrawRectSolid(cx - 5 + rotX * 0.3f, cy + 2 + bobY, 0.5f, 10, 12, colSkinShadow);
float headX = cx + rotX * 0.4f, headY = cy - 14 + bobY;
C2D_DrawCircleSolid(headX, headY, 0.5f, 19.0f, colSkin);
C2D_DrawCircleSolid(headX - rotX * 0.35f, headY, 0.5f, 18.0f, colSkinShadow);
C2D_DrawCircleSolid(headX + rotX * 0.25f, headY - 1, 0.5f, 17.5f, colSkin);
C2D_DrawEllipseSolid(headX - 19, headY - 21, 0.5f, 38, 16, colHair);
C2D_DrawCircleSolid(headX - 15 + rotX * 0.3f, headY - 8, 0.5f, 6.0f, colHair);
C2D_DrawCircleSolid(headX + 15 + rotX * 0.3f, headY - 8, 0.5f, 6.0f, colHair);
float eyeX = headX + rotX * 0.85f;
C2D_DrawCircleSolid(eyeX - 6, headY - 2, 0.5f, 3.2f, colWhite);
C2D_DrawCircleSolid(eyeX + 6, headY - 2, 0.5f, 3.2f, colWhite);
C2D_DrawCircleSolid(eyeX - 6 + rotX * 0.15f, headY - 2, 0.5f, 1.8f, colBlack);
C2D_DrawCircleSolid(eyeX + 6 + rotX * 0.15f, headY - 2, 0.5f, 1.8f, colBlack);
C2D_DrawEllipseSolid(eyeX - 5, headY + 6, 0.5f, 10, 4, colWhite);
}
int main(int argc, char *argv) {
gfxInitDefault();
C3D_Init(C3D_DEFAULT_CMDBUF_SIZE);
C2D_Init(C2D_DEFAULT_MAX_OBJECTS);
C2D_Prepare();
socBuffer = (u32)memalign(0x1000, 0x100000);
socInit(socBuffer, 0x100000);
curl_global_init(CURL_GLOBAL_ALL);
newsInit();
amis = (Contact*)calloc(MAX_AMIS, sizeof(Contact));
for (int i = 0; i < MAX_AMIS; i++) { amis[i].nom = (char*)calloc(64, 1); amis[i].sub = (char*)calloc(64, 1); }
chatBuffer = (char*)calloc(3072, 1);
strcpy(chatBuffer, "  Appuie sur [A] pour ouvrir la discussion.");
statutServeur = (char*)calloc(64, 1);
strcpy(statutServeur, "Reveil du serveur cloud...");
infoAction = (char*)calloc(64, 1);
sdFiles = (char**)calloc(MAX_FILES, sizeof(char*));
for (int i = 0; i < MAX_FILES; i++) sdFiles[i] = (char*)calloc(128, 1);
u32 micMemSize = 0x30000;
u8* micShared = (u8*)memalign(0x1000, micMemSize);
bool micReady = R_SUCCEEDED(micInit(micShared, micMemSize));
micBuf = (u8*)malloc(0x28000);
C3D_RenderTarget* top = C2D_CreateScreenTarget(GFX_TOP, GFX_LEFT);
C3D_RenderTarget* bottom = C2D_CreateScreenTarget(GFX_BOTTOM, GFX_LEFT);
g_staticBuf = C2D_TextBufNew(4096);
qrData = (u8*)malloc(QR_SIZE);
mapData = (u8*)malloc(MAP_SIZE);
u32 colYellow = C2D_Color32(255, 252, 0, 255), colBlue = C2D_Color32(15, 173, 255, 255), colRed = C2D_Color32(242, 60, 87, 255);
u32 colWhite = C2D_Color32(255, 255, 255, 255), colBg = C2D_Color32(248, 249, 251, 255), colSel = C2D_Color32(255, 253, 210, 255);
u32 colBorder = C2D_Color32(230, 233, 238, 255), colBlack = C2D_Color32(22, 22, 26, 255), colGray = C2D_Color32(130, 135, 145, 255);
u32 colGreen = C2D_Color32(46, 204, 113, 255), colPurple = C2D_Color32(155, 89, 182, 255);
int touchAnchorY = -1, scrollAnchor = 0;
char* qcopy = (char*)malloc(QR_SIZE);
char* copie = (char*)malloc(3072);
char** lignes = (char**)calloc(64, sizeof(char*));
while (aptMainLoop()) {
hidScanInput();
u32 kDown = hidKeysDown(), kHeld = hidKeysHeld();
touchPosition touch;
hidTouchRead(&touch);
avatarAngle += 0.04f;
animTabPos += ((float)ongletActif - animTabPos) * 0.22f;
if (fabsf((float)ongletActif - animTabPos) < 0.005f) animTabPos = (float)ongletActif;
if (micRecording && micReady && micBuf && micPos < 0x26000) {
u32 avail = micGetLastSampleOffset();
if (avail > 0 && avail < 0x4000) { memcpy(micBuf + micPos, micShared, avail); micPos += avail; }
}
frameCounter++;
if (frameCounter == 10 || frameCounter >= 160) {
frameCounter = 11;
verifierConnexionEtSynchro();
}
if (estConnecte) {
if (kDown & KEY_L) { ongletActif = (ongletActif + 2) % 3; if (ongletActif == 0) chargerCarte(); }
if (kDown & KEY_R) { ongletActif = (ongletActif + 1) % 3; if (ongletActif == 0) chargerCarte(); }
if (ongletActif == 1) {
if (modeBas == 1) {
if (kDown & KEY_DOWN && sdCount > 0) sdSel = (sdSel + 1) % sdCount;
if (kDown & KEY_UP && sdCount > 0) sdSel = (sdSel - 1 + sdCount) % sdCount;
if (kDown & KEY_A && sdCount > 0 && nb_amis > 0) { uploaderFichierSD(selection, sdFiles[sdSel]); modeBas = 0; }
if (kDown & KEY_B) modeBas = 0;
} else if (modeBas == 2) {
if (kDown & KEY_A && micReady) {
if (!micRecording) { micPos = 0; MICU_StartSampling(MICU_ENCODING_PCM16_SIGNED, MICU_SAMPLE_RATE_16360, 0, micMemSize - 4, true); micRecording = true; }
else { MICU_StopSampling(); micRecording = false; if (nb_amis > 0) envoyerVocalMicro(selection); modeBas = 0; }
}
if (kDown & KEY_B) { if (micRecording) MICU_StopSampling(); micRecording = false; modeBas = 0; }
} else {
if (kDown & KEY_DOWN && nb_amis > 0) selection = (selection + 1) % nb_amis;
if (kDown & KEY_UP && nb_amis > 0) selection = (selection - 1 + nb_amis) % nb_amis;
if (kDown & KEY_A && nb_amis > 0) ouvrirChat(selection);
if (kDown & KEY_X && nb_amis > 0) envoyerMessage(selection);
if (kDown & KEY_TOUCH && touch.py >= 30 && touch.py <= 198) {
touchAnchorY = touch.py; scrollAnchor = scrollOffset;
} else if ((kHeld & KEY_TOUCH) && touchAnchorY != -1) {
scrollOffset = scrollAnchor + (touch.py - touchAnchorY) / 10;
if (scrollOffset < 0) scrollOffset = 0;
} else touchAnchorY = -1;
if (kDown & KEY_TOUCH && touch.py >= 202 && touch.py <= 238 && nb_amis > 0) {
if (touch.px >= 4 && touch.px <= 78) envoyerMessage(selection);
else if (touch.px >= 82 && touch.px <= 156) { modeBas = 2; micPos = 0; }
else if (touch.px >= 160 && touch.px <= 238) { scannerCarteSD(); modeBas = 1; }
else if (touch.px >= 242 && touch.px <= 316) {
char* url = (char*)calloc(128, 1);
snprintf(url, 127, SERVEUR_URL "/call?id=%d&mode=audio", selection);
requeteHttpBin(false, url, NULL, 0, NULL, 0, NULL);
free(url);
strcpy(infoAction, "Appel audio !");
}
}
}
} else if (ongletActif == 0 && (kDown & KEY_A)) chargerCarte();
else if (ongletActif == 2) {
if (kDown & KEY_A) envoyerNotificationLED("Snap3DS", "Nouveau Snap recu sur ta 2DS !");
if (kDown & KEY_Y) { requeteHttpBin(false, SERVEUR_URL "/logout", NULL, 0, NULL, 0, NULL); estConnecte = false; qrCharge = false; }
}
}
if (kDown & KEY_START) break;
C2D_TextBufClear(g_staticBuf);
C3D_FrameBegin(C3D_FRAME_SYNCDRAW);
C2D_TargetClear(top, estConnecte ? colBg : colYellow);
C2D_SceneBegin(top);
if (!estConnecte) {
dessinerAvatarBitmoji3D(200, 68, 0, avatarAngle);
dessinerTexte("SNAP3DS - CONNEXION", 105, 122, 0.65f, colBlack);
dessinerTexte("Scanne le QR Code en bas avec ton telephone", 48, 155, 0.50f, colBlack);
dessinerTexte(statutServeur, 115, 180, 0.48f, colBlue);
} else {
float baseOffset = (1.0f - animTabPos) * 400.0f;
float offMap = baseOffset - 400.0f;
if (offMap > -400.0f && offMap < 400.0f) {
dessinerTexte("SNAP MAP - CARTE EN DIRECT", offMap + 100, 38, 0.48f, colBlack);
if (mapChargee && mapData != NULL) {
for (int py = 0; py < 140; py += 2) {
for (int px = 0; px < 200; px += 2) {
int idx = (px * 140 + py) * 3;
C2D_DrawRectSolid(offMap + 100 + px, 58 + py, 0.5f, 2, 2, C2D_Color32(mapData[idx + 2], mapData[idx + 1], mapData[idx], 255));
}
}
} else {
C2D_DrawRectSolid(offMap + 70, 58, 0.5f, 260, 140, colGreen);
dessinerTexte("Appuie sur [A] pour charger la carte", offMap + 88, 120, 0.46f, colWhite);
}
dessinerAvatarBitmoji3D(offMap + 45, 130, selection, avatarAngle);
}
float offChat = baseOffset;
if (offChat > -400.0f && offChat < 400.0f) {
for (int i = 0; i < nb_amis && i < 6; i++) {
float y = 38.0f + i * 32.0f;
C2D_DrawRectSolid(offChat + 8, y, 0.5f, 286, 29, (i == selection) ? colSel : colWhite);
C2D_DrawRectSolid(offChat + 8, y + 29, 0.5f, 286, 1, colBorder);
u32 badgeCol = (amis[i].statut == 1) ? colRed : ((amis[i].statut == 2) ? colBlue : colBorder);
C2D_DrawRectSolid(offChat + 14, y + 8, 0.5f, 12, 12, badgeCol);
dessinerTexte(amis[i].nom, offChat + 32, y + 2, 0.46f, colBlack);
dessinerTexte(amis[i].sub, offChat + 32, y + 15, 0.36f, (amis[i].statut > 0) ? badgeCol : colGray);
}
C2D_DrawRectSolid(offChat + 300, 38, 0.5f, 92, 192, colWhite);
C2D_DrawRectSolid(offChat + 300, 38, 0.5f, 92, 22, colYellow);
dessinerTexte("BITMOJI 3D", offChat + 312, 42, 0.42f, colBlack);
dessinerAvatarBitmoji3D(offChat + 346, 125, selection, avatarAngle);
if (strlen(infoAction) > 0) dessinerTexte(infoAction, offChat + 304, 200, 0.36f, colBlue);
}
float offParams = baseOffset + 400.0f;
if (offParams > -400.0f && offParams < 400.0f) {
C2D_DrawRectSolid(offParams + 15, 42, 0.5f, 260, 182, colWhite);
dessinerTexte("PARAMETRES SNAP3DS v4.0", offParams + 25, 50, 0.52f, colBlack);
dessinerTexte("Serveur : Cloud 24/24 Actif", offParams + 25, 76, 0.43f, colGreen);
dessinerTexte("Notifs LED : Automatique", offParams + 25, 96, 0.43f, colGray);
dessinerTexte("[A] Tester Notification LED Bleue", offParams + 25, 134, 0.45f, colBlue);
dessinerTexte("[Y] Deconnecter le compte", offParams + 25, 158, 0.45f, colRed);
dessinerTexte("[START] Quitter", offParams + 25, 182, 0.45f, colBlack);
dessinerAvatarBitmoji3D(offParams + 338, 125, 0, avatarAngle);
}
C2D_DrawRectSolid(0, 0, 0.6f, 400, 32, colYellow);
C2D_DrawRectSolid(animTabPos * 133.0f, 28, 0.7f, 134, 4, colBlack);
dessinerTexte("[L] CARTE", 26, 8, 0.48f, (ongletActif == 0) ? colBlack : colGray);
dessinerTexte("CHAT", 180, 8, 0.52f, (ongletActif == 1) ? colBlack : colGray);
dessinerTexte("PARAMS [R]", 295, 8, 0.48f, (ongletActif == 2) ? colBlack : colGray);
}
C2D_TargetClear(bottom, colWhite);
C2D_SceneBegin(bottom);
if (!estConnecte) {
C2D_DrawRectSolid(0, 0, 0.5f, 320, 28, colBlack);
dessinerTexte("SCANNE CE QR CODE", 88, 6, 0.52f, colYellow);
if (qrCharge && qrData != NULL) {
memcpy(qcopy, qrData, QR_SIZE);
char* ql = strtok(qcopy, "\n");
int qsize = ql ? atoi(ql) : 0;
if (qsize > 10 && qsize < 60) {
float cell = 168.0f / (float)qsize;
float ox = 160.0f - (qsize * cell) / 2.0f, oy = 130.0f - (qsize * cell) / 2.0f;
for (int r = 0; r < qsize; r++) {
ql = strtok(NULL, "\n"); if (!ql) break;
for (int c = 0; c < qsize && ql[c]; c++) {
if (ql[c] == '1') C2D_DrawRectSolid(ox + c * cell, oy + r * cell, 0.5f, cell + 0.5f, cell + 0.5f, colBlack);
}
}
}
} else dessinerTexte(statutServeur, 65, 115, 0.48f, colGray);
} else {
float botBase = (1.0f - animTabPos) * 320.0f;
float botMap = botBase - 320.0f;
if (botMap > -320.0f && botMap < 320.0f) {
C2D_DrawRectSolid(botMap, 0, 0.5f, 320, 28, colGreen);
dessinerTexte("SNAP MAP - CONTROLES", botMap + 78, 6, 0.52f, colWhite);
dessinerTexte("Appuie sur [A] pour actualiser la carte.", botMap + 22, 65, 0.46f, colBlack);
dessinerTexte("Utilise [R] pour revenir sur le Chat.", botMap + 38, 90, 0.46f, colGray);
}
float botChat = botBase;
if (botChat > -320.0f && botChat < 320.0f) {
if (modeBas == 1) {
C2D_DrawRectSolid(botChat, 0, 0.5f, 320, 28, colPurple);
dessinerTexte("IMPORTER DEPUIS CARTE SD", botChat + 58, 6, 0.50f, colWhite);
if (sdCount == 0) dessinerTexte("Aucune photo/video trouvee sur SD.", botChat + 35, 100, 0.46f, colGray);
else {
for (int i = 0; i < sdCount && i < 7; i++) {
float y = 34.0f + i * 24.0f;
if (i == sdSel) C2D_DrawRectSolid(botChat + 6, y, 0.5f, 308, 22, colSel);
const char* fn = strrchr(sdFiles[i], '/');
dessinerTexte(fn ? fn + 1 : sdFiles[i], botChat + 12, y + 3, 0.45f, colBlack);
}
}
dessinerTexte("[A] Envoyer le fichier   [B] Annuler", botChat + 42, 212, 0.45f, colBlack);
} else if (modeBas == 2) {
C2D_DrawRectSolid(botChat, 0, 0.5f, 320, 28, colRed);
dessinerTexte("MESSAGE VOCAL MICRO 2DS", botChat + 62, 6, 0.50f, colWhite);
C2D_DrawCircleSolid(botChat + 160, 110, 0.5f, micRecording ? 38.0f : 30.0f, micRecording ? colRed : colBlue);
dessinerTexte(micRecording ? "ENREGISTREMENT EN COURS..." : "Appuie sur [A] pour parler", botChat + 68, 160, 0.48f, colBlack);
dessinerTexte("[A] Demarrer / Envoyer   [B] Annuler", botChat + 42, 212, 0.45f, colGray);
} else {
C2D_DrawRectSolid(botChat, 0, 0.5f, 320, 28, colBlue);
dessinerTexte((chatActif >= 0 && chatActif < nb_amis) ? amis[chatActif].nom : "Selectionne un ami en haut", botChat + 12, 6, 0.54f, colWhite);
if (scrollOffset > 0) dessinerTexte("^ Historique", botChat + 235, 7, 0.42f, colYellow);
strncpy(copie, chatBuffer, 3071); copie[3071] = '\0';
int totalLignes = 0;
char* l = strtok(copie, "\n");
while (l != NULL && totalLignes < 64) { lignes[totalLignes++] = l; l = strtok(NULL, "\n"); }
int startIdx = totalLignes - 11 - scrollOffset;
if (startIdx < 0) { startIdx = 0; scrollOffset = (totalLignes > 11) ? (totalLignes - 11) : 0; }
float msgY = 34.0f;
for (int i = startIdx; i < totalLignes && msgY < 194.0f; i++) {
bool isMoi = (strcmp(lignes[i], "[MOI]") == 0);
bool isAuthor = (lignes[i][0] == '[');
C2D_DrawRectSolid(botChat + 4, msgY + 1, 0.5f, 3, 12, isMoi ? colRed : colBlue);
dessinerTexte(lignes[i], botChat + 10, msgY, isAuthor ? 0.44f : 0.46f, isAuthor ? (isMoi ? colRed : colBlue) : colBlack);
msgY += 14.0f;
}
C2D_DrawRectSolid(botChat, 200, 0.5f, 320, 40, colBg);
C2D_DrawRectSolid(botChat, 200, 0.5f, 320, 1, colBorder);
C2D_DrawRectSolid(botChat + 4, 205, 0.5f, 74, 30, colYellow);
dessinerTexte("Chat", botChat + 26, 213, 0.46f, colBlack);
C2D_DrawRectSolid(botChat + 82, 205, 0.5f, 74, 30, colRed);
dessinerTexte("Vocal", botChat + 102, 213, 0.46f, colWhite);
C2D_DrawRectSolid(botChat + 160, 205, 0.5f, 78, 30, colPurple);
dessinerTexte("SD Card", botChat + 174, 213, 0.46f, colWhite);
C2D_DrawRectSolid(botChat + 242, 205, 0.5f, 74, 30, colGreen);
dessinerTexte("Appel", botChat + 260, 213, 0.46f, colWhite);
}
}
float botParams = botBase + 320.0f;
if (botParams > -320.0f && botParams < 320.0f) {
C2D_DrawRectSolid(botParams, 0, 0.5f, 320, 28, colBlack);
dessinerTexte("OPTIONS RAPIDES", botParams + 95, 6, 0.52f, colYellow);
dessinerTexte("Utilise [L] pour revenir sur le Chat.", botParams + 38, 65, 0.46f, colBlack);
dessinerTexte("Appuie sur [A] pour allumer la LED bleue.", botParams + 25, 90, 0.46f, colBlue);
}
}
C3D_FrameEnd(0);
}
if (micReady) micExit();
if (micShared) free(micShared);
if (micBuf) free(micBuf);
if (qrData) free(qrData);
if (mapData) free(mapData);
C2D_TextBufDelete(g_staticBuf);
C2D_Fini();
C3D_Fini();
newsExit();
curl_global_cleanup();
socExit();
if (socBuffer) free(socBuffer);
gfxExit();
return 0;
}
EOF
sed -i '/Utilisez le code/d' /c/devkitPro/projets/Snap3DS/source/main.c
cd /c/devkitPro/projets/Snap3DS && make clean && make
