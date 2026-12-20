"""Render dark_mode.svg and light_mode.svg from profile.json, portrait.json and
live GitHub stats. Standard library only, so the Action needs no installs.

    GH_TOKEN=... python scripts/render.py      # fetch stats, write stats.json
    python scripts/render.py --offline         # reuse stats.json (or dashes)
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

THEMES = {
    # Warm palette, same family as caesarzhou.com (lamp-lit charcoal / beige).
    "dark": dict(bg="#1f1a16", panel="#26201b", border="#3b3029", text="#ecdac2",
                 key="#e3a05c", value="#a8c69a", dots="#5c4c40", muted="#8c7a6b",
                 plus="#a8c69a", minus="#e07a6a"),
    "light": dict(bg="#f4ecdf", panel="#efe5d5", border="#dccdb8", text="#3e3026",
                  key="#a4521f", value="#2f6b4f", dots="#c2b19c", muted="#8a7663",
                  plus="#2f6b4f", minus="#b0412f"),
}

FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"
FS = 15.5            # info text size
CW = FS * 0.61       # assumed char width (DejaVu/Menlo ~0.60, Consolas 0.55: leaders stay clear)
LH = 20              # line height
W = 1000
PANEL_X = 408        # info column start
PANEL_END = W - 26   # info column end
DASH = "\u2014"


# ---------------------------------------------------------------- stats
def gql(token, query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-card"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.load(r)
    if out.get("errors"):
        raise RuntimeError(out["errors"])
    return out["data"]


def fetch_stats(token, login):
    q_user = """query($login:String!){user(login:$login){id createdAt followers{totalCount}
      repositoriesContributedTo(contributionTypes:[COMMIT,PULL_REQUEST,REPOSITORY,PULL_REQUEST_REVIEW]){totalCount}}}"""
    u = gql(token, q_user, login=login)["user"]

    q_repos = """query($login:String!,$after:String,$aff:[RepositoryAffiliation]){user(login:$login){
      repositories(first:100,after:$after,ownerAffiliations:$aff){
        pageInfo{hasNextPage endCursor}
        nodes{nameWithOwner isFork isPrivate stargazerCount owner{login} defaultBranchRef{name}}}}}"""
    repos, after = [], None
    while True:
        page = gql(token, q_repos, login=login, after=after,
                   aff=["OWNER", "COLLABORATOR", "ORGANIZATION_MEMBER"])["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]

    owned = [r for r in repos if r["owner"]["login"].lower() == login.lower()]
    public_owned = [r for r in owned if not r["isPrivate"]]
    stars = sum(r["stargazerCount"] for r in public_owned if not r["isFork"])

    # Commits: GitHub's own yearly contribution counts since the account opened.
    created = dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00"))
    now = dt.datetime.now(dt.timezone.utc)
    q_year = """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
      contributionsCollection(from:$from,to:$to){totalCommitContributions restrictedContributionsCount
        contributionCalendar{totalContributions}}}}"""
    commits = contributions = 0
    start = created
    while start < now:
        end = min(start + dt.timedelta(days=365), now)
        c = gql(token, q_year, login=login, **{"from": start.isoformat(), "to": end.isoformat()})
        cc = c["user"]["contributionsCollection"]
        commits += cc["totalCommitContributions"]
        contributions += cc["contributionCalendar"]["totalContributions"]
        start = end

    # Lines of code: additions/deletions of this user's commits on each repo's
    # default branch (forks skipped). Private repos count only if the token sees them.
    q_hist = """query($owner:String!,$name:String!,$id:ID!,$after:String){repository(owner:$owner,name:$name){
      defaultBranchRef{target{...on Commit{history(first:100,after:$after,author:{id:$id}){
        pageInfo{hasNextPage endCursor} nodes{additions deletions}}}}}}}"""
    add = dele = 0
    for r in repos:
        if r["isFork"] or not r["defaultBranchRef"]:
            continue
        owner, name = r["nameWithOwner"].split("/", 1)
        after = None
        while True:
            try:
                d = gql(token, q_hist, owner=owner, name=name, id=u["id"], after=after)
            except Exception as e:  # empty or inaccessible repo: skip it
                print(f"skip {r['nameWithOwner']}: {e}", file=sys.stderr)
                break
            ref = (d["repository"] or {}).get("defaultBranchRef")
            if not ref or not ref["target"]:
                break
            h = ref["target"]["history"]
            add += sum(n["additions"] for n in h["nodes"])
            dele += sum(n["deletions"] for n in h["nodes"])
            if not h["pageInfo"]["hasNextPage"]:
                break
            after = h["pageInfo"]["endCursor"]

    return {
        "created": u["createdAt"],
        "repos": len(public_owned),
        "contributed": u["repositoriesContributedTo"]["totalCount"],
        "stars": stars,
        "followers": u["followers"]["totalCount"],
        "commits": commits,
        "contributions": contributions,
        "loc_add": add,
        "loc_del": dele,
        "updated": now.strftime("%Y-%m-%d"),
    }


def uptime(created_iso):
    if not created_iso:
        return DASH
    s = dt.date.fromisoformat(created_iso[:10])
    t = dt.date.today()
    months = (t.year - s.year) * 12 + t.month - s.month - (t.day < s.day)
    anchor_y, anchor_m = s.year + (s.month - 1 + months) // 12, (s.month - 1 + months) % 12 + 1
    try:
        anchor = dt.date(anchor_y, anchor_m, s.day)
    except ValueError:
        anchor = dt.date(anchor_y, anchor_m, 28)
    days = (t - anchor).days
    plural = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")
    return ", ".join([plural(months // 12, "year"), plural(months % 12, "month"), plural(days, "day")])


# ---------------------------------------------------------------- svg
class Card:
    def __init__(self, theme):
        self.c = THEMES[theme]
        self.out = []
        self.y = 0

    def text(self, x, y, s, fill, anchor="start", extra=""):
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        self.out.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}"{a}{extra}>{escape(str(s))}</text>')

    def rule(self, x0, x1, y):
        if x1 > x0:
            self.out.append(f'<path d="M{x0:.1f} {y:.1f}H{x1:.1f}" stroke="{self.c["dots"]}"/>')

    def leader(self, x0, x1, y):
        if x1 - x0 > 12:
            self.out.append(f'<path d="M{x0:.1f} {y:.1f}H{x1:.1f}" stroke="{self.c["dots"]}" '
                            f'stroke-width="2" stroke-linecap="round" stroke-dasharray="0 7"/>')

    def title(self, t, cursor=False):
        c = self.c
        self.text(PANEL_X, self.y, t, c["text"], extra=' font-weight="bold"')
        x = PANEL_X + len(t) * CW + 10
        if cursor:
            self.out.append(f'<rect x="{x - 4:.1f}" y="{self.y - 13:.1f}" width="8" height="16" fill="{c["key"]}">'
                            '<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;.5;.5;1" '
                            'dur="1.1s" repeatCount="indefinite"/></rect>')
            x += 14
        self.rule(x, PANEL_END, self.y - 5)
        self.y += LH

    def field(self, key, value, x=PANEL_X, end=PANEL_END, value_parts=None):
        c = self.c
        self.text(x, self.y, "\u00b7", c["dots"])
        self.text(x + 16, self.y, key + ":", c["key"])
        if value_parts:  # [(text, colour), ...] right-aligned as one line
            self.out.append(f'<text x="{end}" y="{self.y}" text-anchor="end">' + "".join(
                f'<tspan fill="{col}">{escape(t)}</tspan>' for t, col in value_parts) + "</text>")
            vlen = sum(len(t) for t, _ in value_parts)
        else:
            self.text(end, self.y, value, c["value"], anchor="end")
            vlen = len(str(value))
        self.leader(x + 16 + (len(key) + 1) * CW + 10, end - vlen * CW - 10, self.y - 4)

    def portrait(self, p, theme, x0, y0, w, h):
        rows, cols = p["rows"], p["cols"]
        py = h / rows
        px = min(py * 0.46, w / cols)
        fs = py * 0.92
        ox = x0 + (w - cols * px) / 2
        pal = p["palette"][theme]
        self.out.append(f'<g font-size="{fs:.2f}" font-weight="bold" xml:space="preserve">')
        for r, (line, cols_idx) in enumerate(zip(p["text"][theme], p["color"])):
            runs, cur = [], None
            for j, ch in enumerate(line):
                if ch == " ":
                    cur = None
                    continue
                k = cols_idx[j]
                if cur is None or cur[0] != k:
                    cur = [k, [], []]
                    runs.append(cur)
                cur[1].append(f"{ox + j * px:.1f}")
                cur[2].append(ch)
            if not runs:
                continue
            spans = "".join(f'<tspan x="{" ".join(xs)}" fill="{pal[k]}">{escape("".join(chs))}</tspan>'
                            for k, xs, chs in runs)
            self.out.append(f'<text y="{y0 + (r + 0.8) * py:.1f}">{spans}</text>')
        self.out.append("</g>")


def fmt(n):
    return DASH if n is None else f"{n:,}"


def render(theme, prof, portrait, s):
    c = THEMES[theme]
    card = Card(theme)
    card.y = 46

    card.title(prof["title"], cursor=True)
    for i, sec in enumerate(prof["sections"]):
        if i:
            card.y += LH * 0.6
        if sec.get("title"):
            card.title(sec["title"])
        for k, v in sec["fields"]:
            card.field(k, v.replace("{uptime}", uptime(s.get("created"))))
            card.y += LH

    card.y += LH * 0.6
    card.title("- GitHub Stats")
    mid = PANEL_X + (PANEL_END - PANEL_X) * 0.52
    card.field("Repos", None, end=mid - 14, value_parts=[
        (fmt(s.get("repos")), c["value"]), (" {", c["muted"]), ("Contrib: ", c["key"]),
        (fmt(s.get("contributed")), c["value"]), ("}", c["muted"])])
    card.field("Stars", fmt(s.get("stars")), x=mid)
    card.y += LH
    card.field("Commits", fmt(s.get("commits")), end=mid - 14)
    card.field("Followers", fmt(s.get("followers")), x=mid)
    card.y += LH
    a, d = s.get("loc_add"), s.get("loc_del")
    net = None if a is None else a - d
    card.field("Lines of Code", None, value_parts=[
        (fmt(net), c["value"]), (" (", c["muted"]), (fmt(a), c["plus"]), ("++", c["plus"]),
        (", ", c["muted"]), (fmt(d), c["minus"]), ("--", c["minus"]), (")", c["muted"])])
    card.y += LH

    H = int(card.y + 14)
    body = card.out
    card.out = []
    card.portrait(portrait, theme, 22, 22, PANEL_X - 50, H - 44)

    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
            f'font-family="{FONT}" font-size="{FS}">'
            f'<title>Caesar Zhou ({prof["login"]}) on GitHub</title>'
            f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="16" fill="{c["bg"]}" stroke="{c["border"]}"/>')
    return "\n".join([head] + card.out + body + ["</svg>", ""])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip the API; use stats.json")
    a = ap.parse_args()

    prof = json.loads((ROOT / "profile.json").read_text())
    portrait = json.loads((ROOT / "portrait.json").read_text())
    cache = ROOT / "stats.json"
    stats = json.loads(cache.read_text()) if cache.exists() else {}

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not a.offline and token:
        try:
            stats = fetch_stats(token, prof["login"])
            cache.write_text(json.dumps(stats, indent=2) + "\n")
        except Exception as e:
            print(f"stats fetch failed, keeping cached values: {e}", file=sys.stderr)
    elif not a.offline:
        print("no GH_TOKEN; rendering cached stats", file=sys.stderr)

    for theme in THEMES:
        (ROOT / f"{theme}_mode.svg").write_text(render(theme, prof, portrait, stats))
    print("wrote dark_mode.svg, light_mode.svg", stats.get("updated", "(no stats yet)"))


if __name__ == "__main__":
    main()
