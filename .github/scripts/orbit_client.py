#!/usr/bin/env python3
"""Leitura restrita do Orbit para o check regra-aceite-card (PLANOIA-18).

Somente GET na API publica /api/public/v1, com token escopado tasks:read e
limitado ao projeto PLANOIA. Sem escrita, sem credencial embutida e sem usar
a conexao ampla do OpenBot (Composio).
"""
import json
import os
import re
import urllib.error
import urllib.request

API = "/api/public/v1"
READ_SCOPES = ("tasks:read",)
FIELD_LABEL = re.compile(r"^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9 /_-]{0,40}:")
LIST_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])(?:[ \t]+|$)")


def clean_criterion(text):
    """Texto do criterio sem marcador de lista solto ('-', '*', '1.')."""
    return LIST_MARKER.sub("", (text or "").strip(), count=1).strip()


def has_criterion_text(text):
    return any(clean_criterion(line) for line in (text or "").splitlines())


def _config_defaults():
    """Defaults derivados de .github/regras.json (fonte única)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "regras.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_DEFAULTS = _config_defaults()
DEFAULT_BASE = _DEFAULTS.get("orbit_base_url", "")


class OrbitError(RuntimeError):
    pass


def _request(base, token, path, method="GET"):
    if method != "GET":
        raise OrbitError("somente GET permitido pelo cliente de leitura restrita")
    if not token:
        raise OrbitError("token ausente")
    req = urllib.request.Request(
        base.rstrip("/") + API + path,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "planoia18-orbit-read",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception as exc:  # falha fechada
        raise OrbitError(str(exc)) from exc


def read_card(base, token, workspace_id, project_id, task_id):
    """Le o card do projeto aprovado; qualquer desvio vira OrbitError."""
    status, me = _request(base, token, "/me")
    if status != 200 or not isinstance(me, dict):
        raise OrbitError(f"/me HTTP {status}")
    grants = [w for w in (me.get("workspaces") or []) if w.get("id") == workspace_id]
    if not grants:
        raise OrbitError("token sem acesso ao workspace")
    grant = grants[0]
    scopes = grant.get("scopes") or []
    if not all(s in scopes for s in READ_SCOPES):
        raise OrbitError("token sem tasks:read")
    if grant.get("project_ids") != [project_id]:
        raise OrbitError(f"token nao limitado ao projeto {project_id}: {grant.get('project_ids')}")
    status, projs = _request(base, token, f"/workspaces/{workspace_id}/projects")
    if status != 200 or not isinstance(projs, dict):
        raise OrbitError(f"/projects HTTP {status}")
    ids = [p.get("id") for p in projs.get("items") or []]
    if ids != [project_id]:
        raise OrbitError(f"projetos aprovados inesperados: {ids}")
    status, task = _request(base, token, f"/workspaces/{workspace_id}/tasks/{task_id}")
    if status != 200 or not isinstance(task, dict):
        raise OrbitError(f"/tasks/{task_id} HTTP {status}")
    return task


def acceptance_text(task):
    """Extrai o bloco de aceite da descricao do card.

    Aceita rotulo ou titulo 'Critério de aceite' (com ou sem dois-pontos,
    negrito ou markdown) e o titulo de secao 'Aceite'. Titulos e rotulos
    de campo encerram a secao mesmo antes de qualquer criterio.
    """
    desc = task.get("description") or ""
    out = []
    capture = False
    for line in desc.splitlines():
        plain = line.replace("*", "").strip()
        is_heading = plain.startswith("#")
        content = plain.lstrip("#").strip()
        low = content.lower()
        starts = (low.startswith("critério de aceite") or low.startswith("criterio de aceite")
                  or low == "aceite" or low.startswith("aceite:"))
        if starts:
            capture = True
            rest = content.split(":", 1)[1] if ":" in content else ""
            rest = clean_criterion(rest)
            if rest:
                out.append(rest)
            continue
        if not capture:
            continue
        if is_heading:
            break
        if not content:
            if out:
                break
            continue
        if LIST_MARKER.match(content):
            value = clean_criterion(content)
        elif FIELD_LABEL.match(content):
            break
        else:
            value = content
        if value:
            out.append(value)
    return "\n".join(out).strip()


def read_acceptance(base, token, workspace_id, project_id, task_id):
    return acceptance_text(read_card(base, token, workspace_id, project_id, task_id))


def main():
    import sys
    base = os.environ.get("ORBIT_BASE_URL") or DEFAULT_BASE
    token = os.environ.get("ORBIT_READ_TOKEN", "")
    ws = os.environ.get("ORBIT_WORKSPACE_ID") or _DEFAULTS["orbit_workspace_id"]
    project = os.environ.get("ORBIT_PROJECT_ID") or _DEFAULTS["orbit_project_id"]
    task = sys.argv[1] if len(sys.argv) > 1 else "01a2c7e0-f6d3-75d4-bb35-1824dd7654b1"
    print(read_acceptance(base, token, ws, project, task))


if __name__ == "__main__":
    main()
