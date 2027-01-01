#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Build the Native Modules catalogue from what is published.

Run it from the repository root, and again whenever a module releases:

    python3 tools/build_native_catalogue.py

It reads the library index at https://lib.omnipython.org, each module's
``release-manifest.json`` and the assets of the AudioDSP release the index
pins, and the board test records in ``native-modules/tested.json``. It writes
``native-modules/catalogue.json`` and
``native-modules/index.html``. A build appears only if its file is published:
nothing is taken from a CI matrix. Standard library only. Set GITHUB_TOKEN
(or sign in with ``gh``) to avoid GitHub's anonymous rate limit.
"""

import html
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

INDEX = "https://lib.omnipython.org"
ORG = "https://github.com/PyDevices"
RAW = "https://raw.githubusercontent.com/PyDevices"
MODULES = "gifio jpegio picotts pixelops pngio pymunk qrio svgio tsmux ttfio".split()
ARCHS = {
    "x64": "desktop and the unix port",
    "xtensawin": "ESP32, ESP32-S2, ESP32-S3",
    "rv32imc": "RISC-V ESP32 parts such as ESP32-C3 and ESP32-C6",
    "rv32imafc": "ESP32-P4",
    "armv6m": "Cortex-M0+ such as RP2040",
    "armv7emsp": "Cortex-M4F and M7 with single-precision floats",
}
OUT = Path(__file__).resolve().parent.parent / "native-modules"


def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": "native-catalogue"})
    if "api.github.com" in url:
        token = os.environ.get("GITHUB_TOKEN") or subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()
        if token:
            req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def get_json(url):
    data = get(url)
    return None if data is None else json.loads(data)


def get_text(url):
    data = get(url)
    return None if data is None else data.decode("utf-8")


def example_of(repo, ref, name):
    """The module's simpletest at its release, and the hardware it says it needs.

    The Needs: paragraph comes from main when main has the example, so a
    corrected requirement shows without waiting for the next release.
    """
    texts = {r: get_text(f"{RAW}/{repo}/{r}/examples/{name}_simpletest.py") for r in (ref, "main")}
    text = texts[ref] or texts["main"]
    if not text:
        return None, None
    needs = re.search(r"^Needs:(.*?)(?:\n\s*\n|\"\"\")", texts["main"] or text, re.S | re.M)
    needs = " ".join(needs.group(1).replace("``", "").split()) if needs else None
    return text.rstrip(), needs


def differences(repo, ref):
    """A README section about differences: its heading, and a list of bullets or a paragraph."""
    text = get_text(f"{RAW}/{repo}/{ref}/README.md") or ""
    m = re.search(r"^#+ ([^\n]*differ[^\n]*)\n+(.+?)(?=^#|\Z)", text, re.S | re.M | re.I)
    if not m:
        return None
    heading, body = m.group(1).strip(), m.group(2).strip()
    if re.match(r"[-*] ", body):
        items = re.split(r"^[-*] ", body, flags=re.M)[1:]
        return {"heading": heading, "items": [" ".join(i.split()) for i in items]}
    return {"heading": heading, "text": " ".join(body.split("\n\n")[0].split())}


def native_of(entry_name):
    """Architectures the index installs, by .mpy version."""
    latest = get_json(f"{INDEX}/package/6/{entry_name}/latest.json")
    if not latest or not latest.get("native_v2"):
        return None
    mpy, archs = next(iter(latest["native_v2"].items()))
    return {"mpy": mpy, "archs": list(archs), "deps": latest.get("deps", [])}


def existing_release(name, ref, repo):
    """Link the release the index installs from, wherever it still lives.

    A module that has moved to its own repository but not yet published there
    keeps its earlier release in omnipython-builds. With no release in
    either place, link the source repository.
    """
    for where in dict.fromkeys((repo, "omnipython-builds")):
        if get_json(f"https://api.github.com/repos/PyDevices/{where}/releases/tags/{ref}"):
            return f"{ORG}/{where}/releases/tag/{ref}"
    print(f"{name}: no release tagged {ref}; linking the source repository")
    return f"{ORG}/{name}"


def entry(name, summary, version, license_, source, release, repo, ref, installed,
          archs, mpy, micropython, deps, published_by, files=None):
    example, needs = example_of(repo, ref, name)
    return {
        "name": name, "summary": summary, "version": version, "license": license_,
        "source": source, "release": release, "mpy": mpy, "micropython": micropython,
        "archs": [{"arch": a, "boards": ARCHS.get(a, ""),
                   "file": (files or {}).get(a, f"{name}-{a}.mpy")} for a in archs],
        "deps": [d[0] + (" " + d[1] if len(d) > 1 and d[1] != "latest" else "") for d in deps],
        "omip": installed, "example": example, "needs": needs,
        "differences": differences(repo, ref), "tested_boards": [],
        "published_by": published_by,
    }


def add_tested_boards(entries):
    """Attach board test records after checking them against the published builds."""
    path = OUT / "tested.json"
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SystemExit(f"{path.name}: {e}") from None
    except OSError as e:
        raise SystemExit(f"{path.name}: {e.strerror}") from None
    if not isinstance(records, list):
        raise SystemExit(f"{path.name}: expected a list of board test records")

    by_name = {e["name"]: e for e in entries}
    fields = ("module", "board", "config", "firmware", "version", "arch", "date", "result", "ran")
    for number, record in enumerate(records, 1):
        label = f"{path.name} record {number}"
        if not isinstance(record, dict):
            raise SystemExit(f"{label}: expected an object")
        for field in fields:
            if field not in record:
                raise SystemExit(f"{label}: missing field {field!r}")
            if not isinstance(record[field], str) or not record[field].strip():
                raise SystemExit(f"{label}: {field!r} must be a non-empty string")
        if "note" in record and not isinstance(record["note"], str):
            raise SystemExit(f"{label}: 'note' must be a string")
        try:
            test_date = date.fromisoformat(record["date"])
        except ValueError:
            test_date = None
        if test_date is None or test_date.isoformat() != record["date"]:
            raise SystemExit(f"{label}: 'date' must be a valid date in YYYY-MM-DD format")
        name, arch = record["module"], record["arch"]
        if name not in by_name:
            raise SystemExit(f"{label}: unknown module {name!r} in the catalogue")
        e = by_name[name]
        if arch not in {a["arch"] for a in e["archs"]}:
            raise SystemExit(f"{label}: {name} does not publish architecture {arch!r}")
        if record["result"] not in ("pass", "fail"):
            raise SystemExit(f"{label}: 'result' must be 'pass' or 'fail', got {record['result']!r}")
        e["tested_boards"].append(record)


def main():
    index = {p["name"]: p for p in get_json(f"{INDEX}/index.json")["packages"]}
    pins = get_json(f"{RAW}/lib/main/pins.json")
    entries, skipped = [], []

    for name in MODULES:
        pkg, native = index.get(name), native_of(name)
        if not pkg or not native:
            skipped.append(f"{name}: not in the library index")
            continue
        manifest = get_json(f"{ORG}/{name}/releases/latest/download/release-manifest.json")
        archs = native["archs"]
        if manifest:
            # A module with a Python wrapper publishes its native part as _<name>-<arch>.mpy.
            files = {m.group(1): a for a in manifest["assets"]
                     if (m := re.fullmatch(rf"_?{name}-(\w+)\.mpy", a))}
            built = set(files)
            if built != set(archs):
                print(f"{name}: index {sorted(archs)} differs from release {sorted(built)}; "
                      "listing only what both publish")
            archs = [a for a in archs if a in built]
            release = f"{ORG}/{name}/releases/tag/{manifest['tag']}"
            ref, mp = manifest["tag"], manifest["micropython"]
            pkg = dict(pkg, version=manifest["version"])
        else:
            ref = pins[name]["ref"]
            release = existing_release(name, ref, pins[name]["repository"].split("/")[1])
            mp, files = None, None
        entries.append(entry(name, pkg["description"], pkg["version"], pkg["license"],
                             f"{ORG}/{name}", release, name, ref, f"omip.install(\"{name}\")",
                             archs, native["mpy"], mp, native["deps"], "release" if manifest else "library index", files))

    ref = pins["audiovorbis"]["ref"]
    try:
        rel = get_json(f"https://api.github.com/repos/PyDevices/audiodsp/releases/tags/{ref}")
    except (urllib.error.URLError, OSError) as e:
        rel = None
        skipped.append(f"AudioDSP {ref}: its release could not be fetched ({e})")
    else:
        if rel is None:
            skipped.append(f"AudioDSP {ref}: no release with that tag")
    assets = {a["name"] for a in rel["assets"]} if rel else set()
    found = {}
    for a in sorted(assets):
        m = re.fullmatch(r"(\w+)-(\w+)\.mpy", a)
        if m and a + ".json" in assets:
            found.setdefault(m.group(1), []).append(m.group(2))
    for name, archs in sorted(found.items()):
        meta = get_json(f"{RAW}/audiodsp/{ref}/natmod/{name}/package.json")
        if not meta:
            skipped.append(f"{name}: no package.json at audiodsp {ref}")
            continue
        nr, idx = meta["native_release"], index.get(name)
        native = native_of(name) if idx else None
        if native:
            archs = [a for a in archs if a in native["archs"]]
        archs = [a for a in nr["archs"] + ["rv32imafc"] if a in archs]
        entries.append(entry(name, meta["description"], ref.lstrip("v"), "MIT",
                             f"{ORG}/audiodsp/tree/{ref}/natmod/{name}",
                             f"{ORG}/audiodsp/releases/tag/{ref}", "audiodsp", ref,
                             f"omip.install(\"{name}\")" if native else None, archs, nr["mpy"],
                             nr["micropython"], meta.get("deps", []), "release"))

    pyg = index.get("pygraphics")
    if pyg:
        # A package with native builds for some architectures and pure Python for the rest.
        native = native_of("pygraphics") or {"archs": [], "mpy": None}
        entries.append(entry("pygraphics", pyg["description"], pyg["version"], pyg["license"],
                             f"{ORG}/pygraphics", f"{ORG}/pygraphics/releases/tag/{pins['pygraphics']['ref']}",
                             "pygraphics", pins["pygraphics"]["ref"], "omip.install(\"pygraphics\")",
                             native["archs"], native["mpy"], None, [], "library index"))
        entries[-1]["pure_python"] = True

    add_tested_boards(entries)
    OUT.mkdir(exist_ok=True)
    (OUT / "catalogue.json").write_text(json.dumps(entries, indent=1) + "\n")
    (OUT / "index.html").write_text(page(entries))
    print(f"{len(entries)} entries written to {OUT}")
    for s in skipped:
        print("skipped", s)


def page(entries):
    cards = "\n".join(card(e) for e in entries)
    return TEMPLATE.replace("@@CARDS@@", cards).replace("@@COUNT@@", str(len(entries)))


def tested_boards(records):
    """A one-line count of board results, and the full list to open."""
    if not records:
        return '<p class="meta">Board results: none recorded yet.</p>', ""
    esc = html.escape
    passed = sum(r["result"] == "pass" for r in records)
    failed = len(records) - passed
    count = f"{passed} pass" + (f", {failed} failed" if failed else "")
    rows = []
    for r in records:
        status = "<strong>Failed:</strong> " if r["result"] == "fail" else ""
        note = f" {esc(r['note'])}" if r.get("note") else ""
        # A board config (display, pins) is worth naming when it isn't the firmware build itself.
        config = (f" with <code>{esc(r['config'])}</code>"
                  if r.get("config") and r["config"] not in r["firmware"] else "")
        rows.append(f"<li>{status}<b>{esc(r['board'])}</b>{config} &middot; <code>{esc(r['arch'])}</code> "
                    f"&middot; {esc(r['firmware'])} &middot; {esc(r['module'])} {esc(r['version'])} "
                    f"&middot; {esc(r['date'])}. {esc(r['ran'])}{note}</li>")
    return "", f"<details><summary>Board results: {count}</summary><ul>{''.join(rows)}</ul></details>"


def inline(text):
    """Escape README text and render its code spans, bold, italics and links."""
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append(f"<code>{html.escape(part[1:-1])}</code>")
            continue
        t = html.escape(part)
        t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
        t = re.sub(r"\[([^\]]+)\]\([^)\s]+\)", r"\1", t)
        t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"<i>\1</i>", t)
        out.append(t)
    return "".join(out)


def card(e):
    """One module: what a reader needs to choose it is shown, the rest opens."""
    esc = html.escape
    if e.get("pure_python") and not e["archs"]:
        archs = "Pure Python: one set of files for every board"
        builds = ""
    elif e.get("pure_python"):
        archs = ("Builds: " + " &middot; ".join(f"<code>{esc(a['arch'])}</code>" for a in e["archs"])
                 + " &middot; pure Python for other boards")
        rows = "".join(f"<li><code>{esc(a['arch'])}</code> <span>{esc(a['boards'])}</span></li>"
                       for a in e["archs"])
        builds = ("<details><summary>Builds</summary><p>omip installs the package with native parts for these "
                  "architectures, and the pure Python package on any other board. These are published files, "
                  f"not a claim that a board was tested.</p><ul class=\"archs\">{rows}</ul></details>")
    elif e["archs"]:
        archs = "Builds: " + " &middot; ".join(f"<code>{esc(a['arch'])}</code>" for a in e["archs"])
        rows = "".join(f"<li><code>{esc(a['arch'])}</code> <span>{esc(a['boards'])}</span></li>"
                       for a in e["archs"])
        builds = (f"<details><summary>Builds</summary><p>One file per architecture "
                  f"(<code>{esc(e['archs'][0]['file'].rsplit('-', 1)[0])}-&lt;arch&gt;.mpy</code>). These are published files, "
                  f"not a claim that a board was tested.</p><ul class=\"archs\">{rows}</ul></details>")
    else:
        archs, builds = "No build is published yet", ""
    if e["omip"]:
        install = f"<pre class=\"install\">{esc(e['omip'])}</pre>"
    else:
        install = (f"<p>Download the file for your architecture from <a href=\"{esc(e['release'])}\">the release</a> "
                   f"and copy it to your board's <code>lib</code> folder as <code>{esc(e['name'])}.mpy</code>. "
                   "<code>omip</code> does not install it yet.</p>")
    deps = ", ".join(f"<code>{esc(d)}</code>" for d in e["deps"]) or "none"
    needs = f"<p><b>Depends on:</b> {deps}</p>"
    if e["needs"]:
        needs += f"<p><b>Needs:</b> {esc(e['needs'])}</p>"
    if e["differences"]:
        d = e["differences"]
        label = f"<b>{esc(d['heading'])}:</b>"
        if "items" in d:
            needs += f"<p>{label}</p><ul>" + "".join(f"<li>{inline(i)}</li>" for i in d["items"]) + "</ul>"
        else:
            needs += f"<p>{label} {inline(d['text'])}</p>"
    title = "Needs and differences" if e["differences"] else "Needs"
    needs = f"<details><summary>{title}</summary>{needs}</details>"
    versions = f"v{esc(e['version'])}" + (f" &middot; .mpy {esc(e['mpy'])}" if e["mpy"] else "")
    if e["micropython"]:
        versions += f" &middot; MicroPython {esc(e['micropython'])}"
    no_results, results = tested_boards(e["tested_boards"])
    example = (f"<details><summary>Example</summary><pre>{esc(e['example'])}</pre></details>"
               if e["example"] else f"<p class=\"meta\">Examples: see the <a href=\"{esc(e['source'])}\">source repository</a>.</p>")
    terms = " ".join([e["name"], e["summary"]] + [a["arch"] + " " + a["boards"] for a in e["archs"]] + e["deps"])
    return (f"<article class=\"nm\" id=\"{esc(e['name'])}\" data-search=\"{esc(terms.lower())}\">\n"
            f"<h2>{esc(e['name'])}</h2><p>{esc(e['summary'])}</p>\n"
            f"<p class=\"meta\">{versions} &middot; {esc(e['license'])} &middot; "
            f"<a href=\"{esc(e['source'])}\">source</a> &middot; <a href=\"{esc(e['release'])}\">release</a></p>\n"
            f"<p class=\"meta\">{archs}</p>{no_results}{install}\n"
            f"{results}{builds}{needs}{example}\n</article>")


TEMPLATE = Path(__file__).with_name("native_catalogue_template.html").read_text()

if __name__ == "__main__":
    main()
