
@app.route("/auto_cookie")
def auto_cookie():
    global context_snap, page_snap
    raw = request.args.get("c", "")
    if context_snap and raw:
        ck = []
        for pair in raw.split(";"):
            if "=" in pair:
                k, v = pair.strip().split("=", 1)
                ck.append({"name": k, "value": v, "domain": ".snapchat.com", "path": "/", "secure": True})
        if ck:
            context_snap.add_cookies(ck)
            page_snap.goto(SNAP_WEB)
            return '<body style="background:#FFFC00;font-family:sans-serif;text-align:center;padding:50px;"><h1>✅ 2DS Connectee !</h1><p>Tu peux fermer cette page, tes messages arrivent sur ta console.</p></body>'
    return "Aucun cookie detecte."
threading.Thread(target=worker, daemon=True).start()
app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
