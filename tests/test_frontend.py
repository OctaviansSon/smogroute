def test_frontend_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "SmogRoute" in r.text and 'name="viewport"' in r.text   # mobile viewport tag present


def test_static_assets_are_served(client):
    assert client.get("/static/app.js").status_code == 200
    css = client.get("/static/style.css")
    assert css.status_code == 200 and "@media (max-width: 719px)" in css.text


def test_i18n_has_same_keys_in_both_languages():
    import json, subprocess
    js = "const window={};" + open("app/static/i18n.js", encoding="utf-8").read() + "\nconsole.log(JSON.stringify(I18N));"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    assert set(data["ru"]) == set(data["en"]), set(data["ru"]) ^ set(data["en"])
    assert set(data["ru"]["reason"]) == set(data["en"]["reason"])


def test_sources_expose_attribution(client):
    src = {s["name"]: s for s in client.get("/sources").json()}
    assert src["open_meteo"]["homepage"].startswith("https://") and src["open_meteo"]["title"] == "Open-Meteo"
    assert all(s["homepage"] for s in src.values())


def test_design_is_flat_no_motion_no_rounded_corners():
    css = open("app/static/style.css", encoding="utf-8").read()
    import re
    assert "@keyframes" not in css
    assert all(v.replace("!important","").strip() == "none" for v in re.findall(r"animation:\s*([^;]+);", css))  # only the 'turn it off' rule
    assert all(v.replace("!important", "").strip() == "none" for v in re.findall(r"transition:\s*([^;]+);", css))
    assert "border-radius: 0" in css or "border-radius:0" in css


def test_map_tab_and_leaflet_are_wired(client):
    html = client.get("/").text
    assert 'data-tab="map"' in html and "leaflet@1.9.4" in html and 'id="map-canvas"' in html
