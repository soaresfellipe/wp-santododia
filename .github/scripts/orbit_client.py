#!/usr/bin/env python3
"""Leitura restrita do Orbit para o check regra-aceite-card (PLANOIA-18).

Somente GET na API publica /api/public/v1, com token escopado tasks:read e
limitado ao projeto PLANOIA. Sem escrita, sem credencial embutida e sem usar
a conexao ampla do OpenBot (Composio).
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE = "https://orbit.amicatek.app"
API = "/api/public/v1"
READ_SCOPES = ("tasks:read", "tasks:write")


class OrbitError(RuntimeError):
    pass


def _request(base, token, path, method="GET", body=None):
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
    if not any(s in scopes for s in READ_SCOPES):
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
    negrito ou markdown) e o titulo de secao 'Aceite'.
    """
    desc = task.get("description") or ""
    lines = desc.splitlines()
    out = []
    capture = False
    for line in lines:
        plain = line.replace("*", "")
        is_heading = plain.lstrip().startswith("#")
        plain = plain.lstrip("#").lstrip("-").lstrip(" ")
        low = plain.strip().lower()
        starts = low.startswith("critério de aceite") or low.startswith("criterio de aceite") or low == "aceite" or low.startswith("aceite:")
        if starts:
            capture = True
            rest = plain.split(":", 1)[1].strip() if ":" in plain else ""
            if rest:
                out.append(rest)
            continue
        if capture:
            if not plain.strip() or (is_heading and out):
                break
            out.append(plain.strip())
    return "\n".join(out).strip()


def read_acceptance(base, token, workspace_id, project_id, task_id):
    return acceptance_text(read_card(base, token, workspace_id, project_id, task_id))


def main():
    import sys
    base = os.environ.get("ORBIT_BASE_URL", DEFAULT_BASE)
    token = os.environ.get("ORBIT_READ_TOKEN", "")
    ws = os.environ.get("ORBIT_WORKSPACE_ID", "01a231cb-ea97-721d-b9b2-e83e597f7034")
    project = os.environ.get("ORBIT_PROJECT_ID", "01a28fb4-9c24-7161-bcd2-d4a2fc230f24")
    task = sys.argv[1] if len(sys.argv) > 1 else "01a2c7e0-f6d3-75d4-bb35-1824dd7654b1"
    print(read_acceptance(base, token, ws, project, task))


if __name__ == "__main__":
    main()
