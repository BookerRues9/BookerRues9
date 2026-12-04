#!/usr/bin/env python3
"""
Updates the profile README with the public repositories you actually worked
on recently, and draws the language / stats cards as SVG files in this repo
(no third-party card service, so the images never break).

Runs from .github/workflows/update-profile.yml. Settings (env vars):
  GH_USER   GitHub user (default: the repo owner)
  DAYS      a repo counts as "updated" if pushed in the last DAYS days (180)
  MAX_REPOS how many repos to list (6)
  EXCLUDE   comma-separated repo names to never show
Only public, non-fork, non-archived repos are used; private repos are never read.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from xml.sax.saxutils import escape

USER = os.environ.get("GH_USER") or os.environ.get("GITHUB_REPOSITORY_OWNER", "")
DAYS = int(os.environ.get("DAYS", "180"))
MAX_REPOS = int(os.environ.get("MAX_REPOS", "6"))
EXCLUDE = {x.strip().lower() for x in os.environ.get("EXCLUDE", "").split(",") if x.strip()}
TOKEN = os.environ.get("GITHUB_TOKEN", "")
FIXTURE = os.environ.get("FIXTURE")  # offline test data (JSON)

ACCENT = "#8957e5"
LANG_COLORS = {
    "C++": "#f34b7d", "C": "#555555", "Java": "#b07219", "Kotlin": "#A97BFF",
    "Python": "#3572A5", "Shell": "#89e051", "CMake": "#DA3434", "Makefile": "#427819",
    "Ruby": "#701516", "GLSL": "#5686a5", "Game Maker Language": "#71b417",
    "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "HTML": "#e34c26", "CSS": "#663399",
    "Objective-C": "#438eff", "Objective-C++": "#6866fb", "Dockerfile": "#384d54",
    "Batchfile": "#C1F12E", "PowerShell": "#012456", "Groovy": "#4298b8", "Lua": "#000080",
    "C#": "#178600", "Assembly": "#6E4C13", "Rust": "#dea584", "Go": "#00ADD8",
}
# Build glue, not "technologies you use"
IGNORE_LANGS = {"Makefile", "Batchfile", "Dockerfile", "Roff", "M4", "Meson", "Starlark"}


def api(path):
    req = urllib.request.Request("https://api.github.com/" + path.lstrip("/"))
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "profile-readme")
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def graphql(query, variables):
    if not TOKEN:
        return None
    body = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", data=body, method="POST")
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("User-Agent", "profile-readme")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r).get("data")
    except Exception as e:
        print("graphql:", e, file=sys.stderr)
        return None


def load():
    if FIXTURE:
        return json.load(open(FIXTURE))
    repos = []
    page = 1
    while True:
        batch = api(f"users/{USER}/repos?type=owner&sort=pushed&per_page=100&page={page}")
        repos += batch
        if len(batch) < 100:
            break
        page += 1
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)
    for r in repos:
        r["_pushed"] = r["pushed_at"]
        recent = (not r.get("private") and not r.get("fork") and not r.get("archived")
                  and r["name"].lower() != USER.lower() and r["name"].lower() not in EXCLUDE
                  and dt.datetime.fromisoformat(r["pushed_at"].replace("Z", "+00:00")) >= cutoff)
        r["_recent"] = recent
        r["_langs"] = api(f"repos/{USER}/{r['name']}/languages") if recent else {}
    data = graphql("""query($u:String!){user(login:$u){contributionsCollection{
        totalCommitContributions totalPullRequestContributions totalIssueContributions}}}""", {"u": USER})
    contrib = (data or {}).get("user", {}).get("contributionsCollection") if data else None
    return {"repos": repos, "contrib": contrib}


def color(lang):
    if lang in LANG_COLORS:
        return LANG_COLORS[lang]
    h = sum(ord(c) * 31 ** i for i, c in enumerate(lang)) % 360
    return f"hsl({h},55%,55%)"


SVG_STYLE = """<style>
  .bg{fill:#ffffff;stroke:#d0d7de}
  .t{fill:#24292f;font:600 15px 'Segoe UI',Ubuntu,Helvetica,Arial,sans-serif}
  .l{fill:#57606a;font:400 12px 'Segoe UI',Ubuntu,Helvetica,Arial,sans-serif}
  .v{fill:#24292f;font:600 13px 'Segoe UI',Ubuntu,Helvetica,Arial,sans-serif}
  @media (prefers-color-scheme: dark){
    .bg{fill:#0d1117;stroke:#30363d} .t,.v{fill:#e6edf3} .l{fill:#8b949e}
  }
</style>"""


def langs_svg(totals, title):
    items = sorted(((k, v) for k, v in totals.items() if k not in IGNORE_LANGS and v > 0),
                   key=lambda x: -x[1])
    total = sum(v for _, v in items) or 1
    top = items[:8]
    other = total - sum(v for _, v in top)
    if other > 0:
        top.append(("Other", other))
    w, rows = 400, (len(top) + 1) // 2
    h = 78 + rows * 24
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
           SVG_STYLE, f'<rect class="bg" x="0.5" y="0.5" rx="6" width="{w-1}" height="{h-1}"/>',
           f'<text class="t" x="20" y="30">{escape(title)}</text>',
           f'<clipPath id="c"><rect x="20" y="44" width="{w-40}" height="8" rx="4"/></clipPath><g clip-path="url(#c)">']
    x = 20.0
    for name, v in top:
        bw = (w - 40) * v / total
        out.append(f'<rect x="{x:.2f}" y="44" width="{bw + 0.5:.2f}" height="8" fill="{color(name) if name != "Other" else "#8b949e"}"/>')
        x += bw
    out.append("</g>")
    for i, (name, v) in enumerate(top):
        cx, cy = 20 + (i % 2) * 190, 76 + (i // 2) * 24
        c = color(name) if name != "Other" else "#8b949e"
        out.append(f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{c}"/>'
                   f'<text class="l" x="{cx + 16}" y="{cy}">{escape(name)} {100 * v / total:.1f}%</text>')
    if not items:
        out.append('<text class="l" x="20" y="76">No recent public activity</text>')
    out.append("</svg>")
    return "\n".join(out)


def stats_svg(stats):
    w, h = 400, 46 + 26 * len(stats)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
           SVG_STYLE, f'<rect class="bg" x="0.5" y="0.5" rx="6" width="{w-1}" height="{h-1}"/>',
           f'<text class="t" x="20" y="30">{escape(USER)} on GitHub</text>']
    for i, (label, value) in enumerate(stats):
        y = 58 + i * 26
        out.append(f'<circle cx="25" cy="{y - 4}" r="4" fill="{ACCENT}"/>'
                   f'<text class="l" x="38" y="{y}">{escape(label)}</text>'
                   f'<text class="v" x="{w - 20}" y="{y}" text-anchor="end">{escape(str(value))}</text>')
    out.append("</svg>")
    return "\n".join(out)


def table(recent):
    if not recent:
        return "_No public repositories updated recently._"
    rows = ["| Project | What it is | Main languages | Updated |", "|---|---|---|---|"]
    for r in recent:
        langs = [k for k, _ in sorted(r["_langs"].items(), key=lambda x: -x[1]) if k not in IGNORE_LANGS][:3]
        desc = (r.get("description") or "").replace("|", "\\|").strip() or "—"
        stars = f" ⭐{r['stargazers_count']}" if r.get("stargazers_count") else ""
        date = dt.datetime.fromisoformat(r["_pushed"].replace("Z", "+00:00")).strftime("%b %Y")
        rows.append(f"| [**{r['name']}**]({r['html_url']}){stars} | {desc} | {', '.join(langs) or '—'} | {date} |")
    return "\n".join(rows)


def badges(totals):
    items = [k for k, v in sorted(totals.items(), key=lambda x: -x[1]) if k not in IGNORE_LANGS][:8]
    out = []
    for k in items:
        label = k.replace("-", "--").replace("_", "__").replace(" ", "_")
        label = urllib.request.quote(label, safe="_")
        out.append(f"![{k}](https://img.shields.io/badge/{label}-6f42c1?style=for-the-badge)")
    return "\n".join(out)


def replace(text, key, body):
    pat = re.compile(rf"(<!-- {key}:START -->)(.*?)(<!-- {key}:END -->)", re.S)
    if not pat.search(text):
        print(f"marker {key} not found, skipped", file=sys.stderr)
        return text
    return pat.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text)


def main():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    data = load()
    repos = data["repos"]
    recent = [r for r in repos if r.get("_recent")]
    totals = {}
    for r in recent:
        for k, v in r["_langs"].items():
            totals[k] = totals.get(k, 0) + v
    public = [r for r in repos if not r.get("private") and not r.get("fork")]
    stats = [("Repositories updated (last %d days)" % DAYS, len(recent)),
             ("Public repositories", len(public)),
             ("Stars earned", sum(r.get("stargazers_count", 0) for r in public))]
    c = data.get("contrib")
    if c:
        stats.append(("Commits (last year)", c["totalCommitContributions"]))
        stats.append(("Pull requests (last year)", c["totalPullRequestContributions"]))
    os.makedirs(os.path.join(root, "assets"), exist_ok=True)
    open(os.path.join(root, "assets/languages.svg"), "w").write(langs_svg(totals, "Languages in recently updated repos"))
    open(os.path.join(root, "assets/stats.svg"), "w").write(stats_svg(stats))

    p = os.path.join(root, "README.md")
    text = open(p, encoding="utf-8").read()
    text = replace(text, "RECENT", table(recent[:MAX_REPOS]))
    text = replace(text, "LANG_BADGES", badges(totals))
    text = replace(text, "UPDATED", "Last updated: " + dt.date.today().strftime("%B %Y"))
    open(p, "w", encoding="utf-8").write(text)
    print(f"{len(recent)} recent repos, {len(totals)} languages")


if __name__ == "__main__":
    main()
