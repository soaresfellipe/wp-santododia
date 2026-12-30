#!/usr/bin/env python3
"""Gates mecânicos das regras em texto (PLANOIA-18 / Frente B).

Uso: python3 .github/scripts/regras.py <trailer|aceite|fechamento>
Lê a config em .github/regras.json e os dados do PR via API do GitHub.
Sem chamada de modelo; falha fechada quando falta dado.
"""
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, ".github", "regras.json")


def load_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check_trailer(commits, cfg):
    errors = []
    patterns = [p.lower() for p in cfg["droid_author_patterns"]]
    trailer = re.compile(cfg["droid_trailer_pattern"], re.MULTILINE | re.IGNORECASE)
    if not commits:
        return ["nenhum commit encontrado no PR"]
    for c in commits:
        author = ((c.get("author_name") or "") + " " + (c.get("author_email") or "")).lower()
        if any(p in author for p in patterns):
            msg = c.get("message") or ""
            if not trailer.search(msg):
                sha = (c.get("sha") or "?")[:12]
                errors.append(f"commit {sha} de autor Droid sem trailer Co-authored-by do factory-droid")
    return errors


def check_aceite(body, cfg):
    errors = []
    body = body or ""
    has_card = re.search(cfg["card_url_pattern"], body) or re.search(cfg["card_id_pattern"], body)
    if not has_card:
        errors.append("PR sem card do Orbit vinculado (URL ou identificador)")
    ok = False
    for line in body.splitlines():
        plain = line.replace("*", "")
        m = re.match(r"(?i)^\s*crit[ée]rio de aceite\s*:\s*(.+?)\s*$", plain)
        if m and m.group(1).strip():
            ok = True
            break
    if not ok:
        errors.append("critério de aceite ausente ou vazio no corpo do PR/card")
    return errors


def check_fechamento(body, cfg, extra=""):
    errors = []
    combined = (body or "") + "\n" + (extra or "")
    closing = re.search(cfg["closing_pattern"], combined)
    if not closing:
        return []
    blocks = re.split(r"\n\s*\n", combined)
    best_missing = list(cfg["closing_fields"])
    for block in blocks:
        missing = []
        for field in cfg["closing_fields"]:
            pat = re.compile(
                r"(?im)^\s*(?:[-*]\s*)?(?:\*\*)?"
                + re.escape(field)
                + r"(?:\*\*)?\s*:\s*(.+?)\s*$"
            )
            m = pat.search(block)
            if not m or not m.group(1).strip() or m.group(1).strip().strip("*").strip() == "":
                missing.append(field)
        if len(missing) < len(best_missing):
            best_missing = missing
        if not missing:
            return []
    for field in best_missing:
        errors.append(f"registro de fechamento sem campo {field} preenchido no mesmo bloco")
    return errors


def gh_api(path):
    base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN ausente")
    req = urllib.request.Request(base + path, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "planoia18-regras",
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def gh_paginated(path):
    sep = "&" if "?" in path else "?"
    items = []
    page = 1
    while True:
        batch = gh_api(f"{path}{sep}per_page=100&page={page}")
        if not isinstance(batch, list):
            return batch
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def fetch_pr():
    repo = os.environ["GITHUB_REPOSITORY"]
    number = os.environ["PR_NUMBER"]
    return gh_api(f"/repos/{repo}/pulls/{number}")


def fetch_commits():
    repo = os.environ["GITHUB_REPOSITORY"]
    number = os.environ["PR_NUMBER"]
    raw = gh_paginated(f"/repos/{repo}/pulls/{number}/commits")
    return [{
        "sha": c.get("sha"),
        "message": c.get("commit", {}).get("message", ""),
        "author_name": c.get("commit", {}).get("author", {}).get("name", ""),
        "author_email": c.get("commit", {}).get("author", {}).get("email", ""),
    } for c in raw]


def run(rule, cfg):
    if rule == "trailer":
        return check_trailer(fetch_commits(), cfg)
    if rule == "aceite":
        return check_aceite(fetch_pr().get("body", ""), cfg)
    if rule == "fechamento":
        repo = os.environ["GITHUB_REPOSITORY"]
        number = os.environ["PR_NUMBER"]
        comments = gh_paginated(f"/repos/{repo}/issues/{number}/comments")
        extra = "\n\n".join((c.get("body") or "") for c in comments) if isinstance(comments, list) else ""
        return check_fechamento(fetch_pr().get("body", ""), cfg, extra)
    raise SystemExit(f"regra desconhecida: {rule}")


def main():
    rule = sys.argv[1] if len(sys.argv) > 1 else ""
    cfg = load_config()
    try:
        errors = run(rule, cfg)
    except Exception as e:  # falha fechada
        errors = [f"falha ao avaliar a regra: {e}"]
    if errors:
        print(f"FALHOU regra {rule}:")
        for e in errors:
            print(f"- {e}")
        sys.exit(1)
    print(f"OK regra {rule}")


if __name__ == "__main__":
    main()
