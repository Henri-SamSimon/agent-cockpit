"""The contract between the parts: what a connector may say, and how the answers become one map.

A connector answers {"nodes": [...], "links": [...]}. `check` keeps only the fields below and refuses the rest of the
answer with one clear sentence when a field is wrong. `merge` puts all answers under one hub.
"""
import math
import re

KINDS = ("hub", "area", "session", "subagent", "machine", "service", "schedule", "gate", "knowledge", "tool", "custom")
STATES = ("working", "waiting", "idle", "done", "failed", "off")
HUB = "hub"
LONGEST = 160      # signs in a name or a detail; the page shows one line


class ContractError(ValueError):
    """An answer that does not fit the contract. The text names the box and the field."""


def slug(name):
    """The id of an area: "Human Resources" becomes "human-resources"."""
    id = re.sub(r"[^\w]+", "-", name.lower()).strip("-") or "area"
    return "hub-area" if id == HUB else id


def check(answer):
    """The answer of a connector with only the known fields, or a ContractError."""
    if not isinstance(answer, dict) or not isinstance(answer.get("nodes"), list) or not isinstance(answer.get("links", []), list):
        raise ContractError('the answer must be {"nodes": [...], "links": [...]}')
    return {"nodes": [_node(n) for n in answer["nodes"]], "links": [_link(k) for k in answer.get("links", [])]}


def _node(node):
    if not isinstance(node, dict):
        raise ContractError("a node must be an object")
    where = f"node {str(node.get('id'))[:60]!r}"
    kind, state = node.get("kind", "custom"), node.get("state", "idle")
    if kind not in KINDS:
        raise ContractError(f"{where}: kind must be one of {', '.join(KINDS)}")
    if state not in STATES:
        raise ContractError(f"{where}: state must be one of {', '.join(STATES)}")
    clean = {"id": _text(node, "id", where), "name": _text(node, "name", where), "kind": kind, "state": state}
    for key in ("parent", "detail"):
        if node.get(key) not in (None, ""):
            clean[key] = _text(node, key, where)
    numbers = node.get("numbers") or {}
    if not isinstance(numbers, dict) or not all(isinstance(k, str) and _number(v) for k, v in numbers.items()):
        raise ContractError(f"{where}: numbers must be names with numbers")
    if numbers:
        clean["numbers"] = {k[:LONGEST]: v for k, v in numbers.items()}
    if node.get("at") is not None:
        if not _number(node["at"]):
            raise ContractError(f"{where}: at must be a time in seconds")
        clean["at"] = node["at"]
    return clean


def _link(link):
    if not isinstance(link, dict):
        raise ContractError("a link must be an object")
    clean = {key: _text(link, key, "link") for key in ("from", "to")}
    if link.get("label"):
        clean["label"] = _text(link, "label", "link")
    return clean


def _text(row, key, where):
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{where}: {key} must be a text")
    value = " ".join(value.split())
    return value if key in ("id", "parent", "from", "to") or len(value) <= LONGEST else value[:LONGEST - 1] + "…"


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def merge(parts, hub_name):
    """One map from checked answers: [(name of the connector, answer)]. The first box with an id wins. A box whose
    parent does not exist, or that would stand inside itself, goes under the hub. Links without both ends are left out."""
    nodes = {HUB: {"id": HUB, "name": hub_name, "kind": "hub", "state": "idle", "source": "cockpit"}}
    links = []
    for source, answer in parts:
        for node in answer["nodes"]:
            nodes.setdefault(node["id"], dict(node, source=source))
        links += answer["links"]
    for node in nodes.values():
        if node["id"] != HUB and (node.get("parent") not in nodes or _in_itself(node, nodes)):
            node["parent"] = HUB
    if any(n["state"] == "working" and n["kind"] in ("session", "subagent") for n in nodes.values()):
        nodes[HUB]["state"] = "working"
    return {"nodes": list(nodes.values()), "links": [k for k in links if k["from"] in nodes and k["to"] in nodes]}


def _in_itself(node, nodes):
    seen, at = {node["id"]}, node.get("parent")
    while at in nodes and at != HUB:
        if at in seen:
            return True
        seen.add(at)
        at = nodes[at].get("parent")
    return False
