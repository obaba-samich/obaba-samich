"""Builds feather.json (the Feather source) from scripts/feather-config.json and each app's GitHub release.

Name, bundle id, version and minimum iOS come from the IPA itself. Feather only offers
an update when the version text changes, so apps that always say 1.0 get their build
number added (1.0.56). What's New is the release notes. An app without a
description in the config shows its README. If a release is missing (builds delete and recreate it) the
app keeps its previous entry. The IPA is only downloaded when the release changed.
"""
import io
import json
import os
import plistlib
import re
import urllib.error
import urllib.request
import zipfile

OWNER = "obaba-samich"
OUT = "feather.json"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "feather-source"})
    token = os.environ.get("GH_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def info_plist(ipa):
    with zipfile.ZipFile(io.BytesIO(ipa)) as z:
        name = next(n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n))
        return plistlib.loads(z.read(name))


def plain(markdown):
    """Feather shows plain text, so drop the markdown marks and use real bullets."""
    text = markdown.replace("\r", "").replace("**", "")
    text = re.sub(r"^(---|# .*)$\n?", "", text, flags=re.M)
    text = re.sub(r"^#+ ", "", text, flags=re.M)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text).replace("`", "")
    text = re.sub(r"^- ", "• ", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def build(app, old):
    repo = f"{OWNER}/{app['repo']}"
    raw = f"https://raw.githubusercontent.com/{repo}/HEAD/"
    try:
        release = json.loads(get(f"https://api.github.com/repos/{repo}/releases/tags/{app['tag']}"))
        asset = next(a for a in release["assets"] if a["name"].endswith(".ipa") and a["state"] == "uploaded")
        if old and old["versionDate"] == asset["updated_at"] and old["size"] == asset["size"]:
            version, build_number, min_ios = old["version"], old["versions"][0]["buildVersion"], old["versions"][0]["minOSVersion"]
            name, bundle_id = old["name"], old["bundleIdentifier"]
        else:
            info = info_plist(get(asset["browser_download_url"]))
            build_number, min_ios = info["CFBundleVersion"], info["MinimumOSVersion"]
            version = info["CFBundleShortVersionString"]
            if version == "1.0":
                version += f".{build_number}"
            name, bundle_id = info.get("CFBundleDisplayName") or info["CFBundleName"], info["CFBundleIdentifier"]
    except (urllib.error.HTTPError, StopIteration) as e:
        if isinstance(e, urllib.error.HTTPError) and e.code != 404:
            raise
        if not old:
            raise SystemExit(f"{repo}: no IPA on release {app['tag']}")
        print(f"{repo}: no IPA right now, keeping the old entry")
        return old

    latest = {
        "version": version,
        "buildVersion": build_number,
        "date": asset["updated_at"],
        "localizedDescription": plain(release["body"] or "") or release["name"],
        "downloadURL": asset["browser_download_url"],
        "size": asset["size"],
        "minOSVersion": min_ios,
    }
    print(f"{repo}: {version}")
    return {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": "obaba",
        "subtitle": app["subtitle"],
        "localizedDescription": app.get("description") or plain(get(raw + "README.md").decode()),
        "iconURL": raw + app["icon"],
        "tintColor": app["tintColor"],
        "category": app["category"],
        "screenshotURLs": [f"{raw}docs/screenshots/{s}.png" for s in app.get("screenshots", [])],
        "versions": [latest],
        "version": version,
        "versionDate": latest["date"],
        "versionDescription": latest["localizedDescription"],
        "downloadURL": latest["downloadURL"],
        "size": latest["size"],
    }


config = json.load(open("scripts/feather-config.json", encoding="utf-8"))
previous = {}
if os.path.exists(OUT):
    for entry in json.load(open(OUT, encoding="utf-8"))["apps"]:
        previous[entry["downloadURL"].split("/")[4]] = entry
source = {**config, "apps": [build(a, previous.get(a["repo"])) for a in config["apps"]], "news": []}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(source, f, indent=2, ensure_ascii=False)
    f.write("\n")
