# HubSpot Support MCP Server

A read-only MCP server that lets Claude answer questions about support tickets, contacts and companies in HubSpot.

Ask Claude things like *"Which high-priority tickets are still open?"* or *"What is going on with Greenleaf IT Services?"*, and it looks the answer up in the CRM through four safe, read-only tools.

## Demo

[Watch the 47-second demo on Loom](https://www.loom.com/share/2f68b6eb43564970afce8dc65fc86dd6)

The demo shows all four tools answering plain questions in Claude Desktop. In one answer the assistant also spots a ticket linked to an empty company record and suggests a cleanup, so the server supports data governance as well as day-to-day support work.

## Why

Support and operations teams spend time clicking through the CRM to answer simple questions. An MCP server gives an AI assistant controlled access to that data: it can read and summarise, but it cannot change anything.

## Tools

| Tool | What it does |
|---|---|
| `search_tickets` | Filter tickets by status, priority and keyword, newest first |
| `get_ticket` | One ticket with its description, contact and company |
| `get_customer` | Look up a contact by email or a company by name, with their tickets |
| `ticket_summary` | Ticket counts by status and by priority |

Every tool is marked read-only for the MCP client, and the HubSpot key only carries read scopes.

## Architecture

```mermaid
flowchart LR
    A[Claude Desktop] -- MCP over stdio --> B[MCP server<br>Python, Docker]
    B -- HTTPS, read-only Service Key --> C[(HubSpot CRM<br>tickets, contacts, companies)]
```

## Security choices

- **Read-only by design.** The server only calls HubSpot's read and search endpoints. The Service Key has read scopes only, so a write would fail even if the code tried.
- **No secrets in code.** The key comes from an environment variable at runtime.
- **Limited output.** Results are capped at 25 records per call, and only the fields needed for support questions are returned.
- **Runs as an unprivileged user** inside the container.
- **Demo data only.** All companies, contacts and tickets are fictional and use `.example` domains.

## Files

| File | Purpose |
|---|---|
| `server/server.py` | the MCP server and its four tools |
| `server/Dockerfile`, `server/requirements.txt` | container build |
| `seed/seed_hubspot.py` | creates the fictional demo data in HubSpot |

## Setup

### 1. HubSpot
1. Create a free HubSpot account.
2. Create two Service Keys (Development → Keys → Service Keys, or Settings → Integrations → Service Keys):
   - **demo-seed** with read and write scopes for contacts, companies and tickets. Only used once to load the demo data.
   - **mcp-read-only** with read scopes for contacts, companies and tickets.

### 2. Load the demo data
```
docker run --rm -e HUBSPOT_SERVICE_KEY=<demo-seed key> -v "${PWD}/seed:/app" -w /app python:3.12-slim sh -c "pip install -q httpx && python seed_hubspot.py"
```
This creates 4 companies, 6 contacts and 12 tickets. Delete the demo-seed key afterwards.

### 3. Build the server
```
docker build -t hubspot-mcp ./server
```

### 4. Connect Claude Desktop
In Claude Desktop, open Settings → Developer → Edit Config, and add:
```json
{
  "mcpServers": {
    "hubspot-support": {
      "command": "docker",
      "args": ["run", "-i", "--rm", "-e", "HUBSPOT_SERVICE_KEY", "hubspot-mcp"],
      "env": { "HUBSPOT_SERVICE_KEY": "<mcp-read-only key>" }
    }
  }
}
```
Quit Claude Desktop fully (on Windows: right-click the tray icon → Quit) and open it again. The four tools appear under the tools menu.

Docker Desktop must be running whenever Claude Desktop starts the server. On Windows, turn on "Start Docker Desktop when you sign in" under Docker Desktop → Settings → General.

### 5. Try it
- "Give me a summary of all support tickets."
- "Which high-priority tickets are new or waiting on us?"
- "Show me everything about the duplicate charge ticket."
- "What tickets does Harbourline Logistics have open?"

## Tools used

Python, MCP Python SDK, httpx, Docker, HubSpot CRM API (v3 objects and search, v4 associations). Cost: €0 per month on HubSpot's free CRM.

## Author

L. Nwafor – AI & Business Automation Specialist · [GitHub](https://github.com/Lnwafor)
