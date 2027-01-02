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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import orbit_client  # noqa: E402
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG_PATH = os.path.join(ROOT, ".github", "regras.json")
MAX_INPUT = 200_000

# Linha de trailer no formato do Git: "Chave: valor" ou "Chave #valor".
TRAILER_LINE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9-]*:[ \t]+\S.*|[A-Za-z][A-Za-z0-9-]*[ \t]+#\S+)$")
ACEITE_LABEL = re.compile(r"^[ \t]*crit[ée]rio de aceite[ \t]*:[ \t]*(.*)$", re.IGNORECASE)
FIELD_LABEL = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9 /_-]{0,40}:")


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def droid_identity(cfg):
    """Identidade canônica do Droid em um só lugar (nome e e-mail)."""
    name = cfg.get("droid_name") or "factory-droid[bot]"
    email = cfg.get("droid_email") or "138933559+factory-droid[bot]@users.noreply.github.com"
    return name, email


def trailer_pattern(cfg):
    name, email = droid_identity(cfg)
    return re.compile(
        r"^Co-authored-by:[ \t]*" + re.escape(name) + r"[ \t]*<" + re.escape(email) + r">[ \t]*$",
        re.IGNORECASE,
    )


def check_trailer(commits, cfg):
    errors = []
    name, email = droid_identity(cfg)
    patterns = [name.lower(), email.lower()]
    trailer = trailer_pattern(cfg)
    if not commits:
        return ["nenhum commit encontrado no PR"]
    for c in commits:
        author = ((c.get("author_name") or "") + " " + (c.get("author_email") or "")).lower()
        if any(p in author for p in patterns):
            msg = (c.get("message") or "").strip()
            paragraphs = [p for p in re.split(r"\n[ \t]*\n", msg) if p.strip()]
            block = paragraphs[-1].splitlines() if paragraphs else []
            # O trailer tem de estar no bloco final de trailers do commit, e o
            # bloco final só pode ter linhas de trailer (não prosa no meio).
            in_trailer_block = bool(block) and all(TRAILER_LINE.match(line) for line in block)
            if not (in_trailer_block and any(trailer.match(line) for line in block)):
                sha = (c.get("sha") or "?")[:12]
                errors.append(f"commit {sha} de autor Droid sem trailer Co-authored-by do factory-droid")
    return errors


def extract_card_id(body, cfg):
    m = re.search(cfg["card_url_pattern"], body or "")
    return m.group(1) if m else None


def _has_aceite(text):
    lines = (text or "")[:MAX_INPUT].splitlines()
    for i, line in enumerate(lines):
        plain = line.replace("*", "")
        m = ACEITE_LABEL.match(plain)
        if not m:
            continue
        if orbit_client.clean_criterion(m.group(1)):
            return True
        # Critério em várias linhas: vale o próximo texto que não seja outro rótulo.
        for nxt in lines[i + 1:]:
            s = nxt.replace("*", "").strip()
            if not s:
                continue
            if ACEITE_LABEL.match(s) or FIELD_LABEL.match(s) or s.startswith("#"):
                break
            if orbit_client.clean_criterion(s):
                return True
    return False


def check_aceite(body, cfg, card_text=None):
    errors = []
    body = (body or "")[:MAX_INPUT]
    has_card = re.search(cfg["card_url_pattern"], body) or re.search(cfg["card_id_pattern"], body)
    if not has_card:
        errors.append("PR sem card do Orbit vinculado (URL ou identificador)")
    if card_text is None:
        ok = _has_aceite(body)
        if not ok:
            errors.append("critério de aceite ausente ou vazio no corpo do PR/card")
        return errors
    # Quando o card é lido no Orbit, ele é a fonte: o campo espelhado no PR não basta.
    if not orbit_client.has_criterion_text(card_text):
        errors.append("critério de aceite ausente ou vazio no card do Orbit")
    return errors


def check_fechamento(body, cfg, extra="", commits=""):
    errors = []
    combined = ((body or "") + "\n" + (extra or ""))[:MAX_INPUT]
    # O GitHub tambem honra palavra de fechamento em mensagem de commit: o gatilho
    # precisa olhar commits, mas o registro Saiu/Quebrou/Tempo/Custo/Fonte continua
    # valendo so no corpo e nos comentarios do PR.
    trigger_input = (combined + "\n" + (commits or ""))[:MAX_INPUT]
    closing = re.search(cfg["closing_pattern"], trigger_input)
    if not closing:
        return []
    blocks = re.split(r"\n[ \t]*\n", combined)
    best_missing = list(cfg["closing_fields"])
    for block in blocks:
        missing = []
        for field in cfg["closing_fields"]:
            pat = re.compile(
                r"(?im)^[ \t]*(?:[-*][ \t]*)?(?:\*\*)?"
                + re.escape(field)
                + r"(?:\*\*)?[ \t]*:[ \t]*(.*)$"
            )
            m = pat.search(block)
            value = (m.group(1) if m else "").strip().strip("*").strip()
            if not value:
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


def _read_orbit_acceptance(cfg, token, card_id):
    return orbit_client.read_acceptance(
        cfg["orbit_base_url"],
        token,
        cfg["orbit_workspace_id"],
        cfg["orbit_project_id"],
        card_id,
    )


def evaluate_aceite(body, cfg, token, read_acceptance):
    """Regra de aceite com fonte definida pela config.

    Com orbit_required=true, o card no Orbit e a unica fonte: sem credencial
    falha fechado (nao usa o espelho do PR). Sem orbit_required, mantem o
    comportamento dos repos sem integracao (espelho no PR; se houver token,
    le o Orbit).
    """
    if cfg.get("orbit_required"):
        if not token:
            return ["ORBIT_READ_TOKEN ausente: este repo exige leitura do card no Orbit (orbit_required)"]
        card_id = extract_card_id(body, cfg)
        if not card_id:
            return ["PR sem URL do card do Orbit (necessária para leitura no Orbit)"]
        try:
            card_text = read_acceptance(cfg, token, card_id)
        except Exception as e:  # falha fechada: sem leitura confiável do card, reprova
            return [f"falha ao ler o card no Orbit: {e}"]
        return check_aceite(body, cfg, card_text=card_text)
    if not token:
        return check_aceite(body, cfg)
    card_id = extract_card_id(body, cfg)
    if not card_id:
        return ["PR sem URL do card do Orbit (necessária para leitura no Orbit)"]
    try:
        card_text = read_acceptance(cfg, token, card_id)
    except Exception as e:
        return [f"falha ao ler o card no Orbit: {e}"]
    return check_aceite(body, cfg, card_text=card_text)


def run(rule, cfg):
    if rule == "trailer":
        return check_trailer(fetch_commits(), cfg)
    if rule == "aceite":
        return evaluate_aceite(fetch_pr().get("body", ""), cfg,
                               os.environ.get("ORBIT_READ_TOKEN", ""),
                               _read_orbit_acceptance)
    if rule == "fechamento":
        repo = os.environ["GITHUB_REPOSITORY"]
        number = os.environ["PR_NUMBER"]
        comments = gh_paginated(f"/repos/{repo}/issues/{number}/comments")
        extra = "\n\n".join((c.get("body") or "") for c in comments) if isinstance(comments, list) else ""
        commits = "\n\n".join((c.get("message") or "") for c in fetch_commits())
        return check_fechamento(fetch_pr().get("body", ""), cfg, extra, commits)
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
