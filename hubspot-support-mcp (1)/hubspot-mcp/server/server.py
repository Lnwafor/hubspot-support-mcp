import os
from typing import Optional

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

API = "https://api.hubapi.com"
TOKEN = os.environ.get("HUBSPOT_SERVICE_KEY", "")
TICKET_PROPS = ["subject", "content", "hs_pipeline_stage", "hs_ticket_priority", "createdate"]
PRIORITIES = ["LOW", "MEDIUM", "HIGH", "URGENT"]
MAX_RESULTS = 25

mcp = MCPServer("hubspot-support")
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
_stage_labels: dict[str, str] = {}


def _client() -> httpx.AsyncClient:
    if not TOKEN:
        raise RuntimeError("HUBSPOT_SERVICE_KEY is not set")
    return httpx.AsyncClient(base_url=API, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30)


async def _stages(c: httpx.AsyncClient) -> dict[str, str]:
    if not _stage_labels:
        r = await c.get("/crm/v3/pipelines/tickets")
        r.raise_for_status()
        for pipeline in r.json()["results"]:
            for s in pipeline["stages"]:
                _stage_labels[s["id"]] = s["label"]
    return _stage_labels


def _ticket(t: dict, labels: dict[str, str]) -> dict:
    p = t.get("properties", {})
    return {
        "id": t["id"],
        "subject": p.get("subject"),
        "status": labels.get(p.get("hs_pipeline_stage") or "", p.get("hs_pipeline_stage")),
        "priority": p.get("hs_ticket_priority"),
        "created": (p.get("createdate") or "")[:10],
    }


async def _associated_ids(c: httpx.AsyncClient, from_obj: str, from_id: str, to_obj: str) -> list[str]:
    r = await c.get(f"/crm/v4/objects/{from_obj}/{from_id}/associations/{to_obj}")
    r.raise_for_status()
    return [str(a["toObjectId"]) for a in r.json().get("results", [])]


async def _batch_read(c: httpx.AsyncClient, obj: str, ids: list[str], props: list[str]) -> list[dict]:
    if not ids:
        return []
    r = await c.post(
        f"/crm/v3/objects/{obj}/batch/read",
        json={"properties": props, "inputs": [{"id": i} for i in ids[:MAX_RESULTS]]},
    )
    r.raise_for_status()
    return r.json().get("results", [])


@mcp.tool(annotations=READ_ONLY)
async def search_tickets(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    keyword: Optional[str] = None,
    limit: int = 10,
) -> dict:
    """Search support tickets. Filter by status (for example "New", "Waiting on us", "Waiting on contact", "Closed"), priority (LOW, MEDIUM, HIGH, URGENT) and a keyword in the subject or description. Returns newest first."""
    async with _client() as c:
        labels = await _stages(c)
        filters = []
        if status:
            ids = [i for i, label in labels.items() if label.lower() == status.strip().lower()]
            if not ids:
                return {"error": f"Unknown status '{status}'.", "valid_statuses": sorted(set(labels.values()))}
            filters.append({"propertyName": "hs_pipeline_stage", "operator": "IN", "values": ids})
        if priority:
            p = priority.strip().upper()
            if p not in PRIORITIES:
                return {"error": f"Unknown priority '{priority}'.", "valid_priorities": PRIORITIES}
            filters.append({"propertyName": "hs_ticket_priority", "operator": "EQ", "value": p})
        body = {
            "properties": TICKET_PROPS,
            "sorts": [{"propertyName": "createdate", "direction": "DESCENDING"}],
            "limit": max(1, min(limit, MAX_RESULTS)),
        }
        if filters:
            body["filterGroups"] = [{"filters": filters}]
        if keyword:
            body["query"] = keyword
        r = await c.post("/crm/v3/objects/tickets/search", json=body)
        r.raise_for_status()
        data = r.json()
        return {"total": data.get("total", 0), "tickets": [_ticket(t, labels) for t in data.get("results", [])]}


@mcp.tool(annotations=READ_ONLY)
async def get_ticket(ticket_id: str) -> dict:
    """Get one support ticket with its full description, the contact who raised it and their company."""
    async with _client() as c:
        labels = await _stages(c)
        r = await c.get(f"/crm/v3/objects/tickets/{ticket_id}", params={"properties": ",".join(TICKET_PROPS)})
        if r.status_code == 404:
            return {"error": f"No ticket with id {ticket_id}."}
        r.raise_for_status()
        t = r.json()
        result = _ticket(t, labels)
        result["description"] = t.get("properties", {}).get("content")
        contacts = await _batch_read(
            c, "contacts", await _associated_ids(c, "tickets", ticket_id, "contacts"),
            ["firstname", "lastname", "email", "jobtitle"],
        )
        companies = await _batch_read(
            c, "companies", await _associated_ids(c, "tickets", ticket_id, "companies"), ["name", "city"],
        )
        result["contacts"] = [
            {
                "name": f"{x['properties'].get('firstname') or ''} {x['properties'].get('lastname') or ''}".strip(),
                "email": x["properties"].get("email"),
                "job_title": x["properties"].get("jobtitle"),
            }
            for x in contacts
        ]
        result["companies"] = [{"name": x["properties"].get("name"), "city": x["properties"].get("city")} for x in companies]
        return result


@mcp.tool(annotations=READ_ONLY)
async def get_customer(email: Optional[str] = None, company_name: Optional[str] = None) -> dict:
    """Look up a customer by contact email or company name, and list their tickets."""
    if not email and not company_name:
        return {"error": "Give an email or a company name."}
    async with _client() as c:
        labels = await _stages(c)
        if email:
            obj, props = "contacts", ["firstname", "lastname", "email", "jobtitle", "company"]
            flt = {"propertyName": "email", "operator": "EQ", "value": email.strip().lower()}
        else:
            obj, props = "companies", ["name", "domain", "city", "industry"]
            flt = {"propertyName": "name", "operator": "CONTAINS_TOKEN", "value": f"*{company_name.strip()}*"}
        r = await c.post(
            f"/crm/v3/objects/{obj}/search",
            json={"filterGroups": [{"filters": [flt]}], "properties": props, "limit": 1},
        )
        r.raise_for_status()
        results = r.json().get("results", [])
        if not results:
            return {"error": "No matching customer found."}
        record = results[0]
        tickets = await _batch_read(c, "tickets", await _associated_ids(c, obj, record["id"], "tickets"), TICKET_PROPS)
        return {
            "type": "contact" if obj == "contacts" else "company",
            "details": {k: v for k, v in record["properties"].items() if k in props},
            "tickets": [_ticket(t, labels) for t in tickets],
        }


@mcp.tool(annotations=READ_ONLY)
async def ticket_summary() -> dict:
    """Count all support tickets by status and by priority."""
    async with _client() as c:
        labels = await _stages(c)

        async def count(prop: str, values: list[str]) -> int:
            r = await c.post(
                "/crm/v3/objects/tickets/search",
                json={"filterGroups": [{"filters": [{"propertyName": prop, "operator": "IN", "values": values}]}], "limit": 1},
            )
            r.raise_for_status()
            return r.json().get("total", 0)

        by_status: dict[str, int] = {}
        for label in sorted(set(labels.values())):
            ids = [i for i, l in labels.items() if l == label]
            by_status[label] = await count("hs_pipeline_stage", ids)
        by_priority = {p: await count("hs_ticket_priority", [p]) for p in PRIORITIES}
        return {"by_status": by_status, "by_priority": by_priority}


if __name__ == "__main__":
    mcp.run()
