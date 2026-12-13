import os
import sys
import httpx

API = "https://api.hubapi.com"
TOKEN = os.environ.get("HUBSPOT_SERVICE_KEY", "")

COMPANIES = [
    {"name": "Northwind Cleaning Supplies (demo)", "domain": "northwind.example", "city": "London", "industry": "WHOLESALE"},
    {"name": "Harbourline Logistics (demo)", "domain": "harbourline.example", "city": "Rotterdam", "industry": "LOGISTICS_AND_SUPPLY_CHAIN"},
    {"name": "Greenleaf IT Services (demo)", "domain": "greenleaf.example", "city": "Dublin", "industry": "INFORMATION_TECHNOLOGY_AND_SERVICES"},
    {"name": "Sonnenfeld Office Supplies (demo)", "domain": "sonnenfeld.example", "city": "Munich", "industry": "WHOLESALE"},
]

CONTACTS = [
    {"firstname": "Anna", "lastname": "Berg", "email": "anna.berg.northwind@example.com", "jobtitle": "Office Manager", "company": 0},
    {"firstname": "Tom", "lastname": "Fischer", "email": "tom.fischer.northwind@example.com", "jobtitle": "Finance Lead", "company": 0},
    {"firstname": "Lisa", "lastname": "de Vries", "email": "lisa.devries.harbourline@example.com", "jobtitle": "Operations Manager", "company": 1},
    {"firstname": "Sean", "lastname": "Murphy", "email": "sean.murphy.greenleaf@example.com", "jobtitle": "IT Administrator", "company": 2},
    {"firstname": "Mara", "lastname": "Klein", "email": "mara.klein.sonnenfeld@example.com", "jobtitle": "Purchasing", "company": 3},
    {"firstname": "Jonas", "lastname": "Weber", "email": "jonas.weber.sonnenfeld@example.com", "jobtitle": "Managing Director", "company": 3},
]

TICKETS = [
    {"subject": "Invoice NW-2026-0412 shows the wrong VAT rate", "content": "Our invoice lists 20% VAT, but the order was zero-rated. Please send a corrected invoice.", "priority": "HIGH", "stage": "Waiting on us", "contact": 1},
    {"subject": "Cannot log in to the customer portal", "content": "Password reset email never arrives. Tried three times today.", "priority": "HIGH", "stage": "New", "contact": 0},
    {"subject": "Delivery for order HL-PO-55230 delayed", "content": "Pallets were expected on 2 December. No tracking update since Monday.", "priority": "HIGH", "stage": "Waiting on us", "contact": 2},
    {"subject": "Request to add a second delivery address", "content": "Please add our Rotterdam warehouse as a second delivery address.", "priority": "LOW", "stage": "Waiting on contact", "contact": 2},
    {"subject": "Duplicate charge on November statement", "content": "We were charged twice for the helpdesk support plan in November.", "priority": "HIGH", "stage": "New", "contact": 3},
    {"subject": "Laptop enrolment fails for new hire", "content": "Device enrolment stops at the MFA step for one new employee.", "priority": "MEDIUM", "stage": "Waiting on us", "contact": 3},
    {"subject": "Question about bulk discount on toner", "content": "Do you offer a discount for orders above 20 toner cartridges?", "priority": "LOW", "stage": "Closed", "contact": 4},
    {"subject": "Missing items in delivery SF-26-1187", "content": "Five binders were missing from the last delivery.", "priority": "MEDIUM", "stage": "New", "contact": 4},
    {"subject": "Change of billing contact", "content": "Please send all invoices to our new finance address from January.", "priority": "LOW", "stage": "Closed", "contact": 5},
    {"subject": "Damaged glass cleaner canisters", "content": "Two 5 L canisters arrived leaking. Photos attached in the original email.", "priority": "MEDIUM", "stage": "Waiting on contact", "contact": 0},
    {"subject": "Contract renewal terms for 2027", "content": "We would like to review the renewal terms before year end.", "priority": "MEDIUM", "stage": "Waiting on us", "contact": 5},
    {"subject": "API access for order status", "content": "Is there an API we can use to check order status automatically?", "priority": "LOW", "stage": "New", "contact": 3},
]


def client() -> httpx.Client:
    if not TOKEN:
        sys.exit("HUBSPOT_SERVICE_KEY is not set")
    return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=30)


def stage_ids(c: httpx.Client) -> tuple[str, dict[str, str]]:
    r = c.get("/crm/v3/pipelines/tickets")
    check(r)
    pipeline = r.json()["results"][0]
    stages = {s["label"].lower(): s["id"] for s in pipeline["stages"]}
    return pipeline["id"], stages


def find(c: httpx.Client, obj: str, prop: str, value: str) -> str | None:
    r = c.post(
        f"/crm/v3/objects/{obj}/search",
        json={"filterGroups": [{"filters": [{"propertyName": prop, "operator": "EQ", "value": value}]}], "limit": 1},
    )
    check(r)
    results = r.json().get("results", [])
    return results[0]["id"] if results else None


def check(r: httpx.Response) -> None:
    if r.is_error:
        sys.exit(f"HubSpot error {r.status_code} on {r.request.method} {r.request.url.path}: {r.text}")


def create(c: httpx.Client, obj: str, props: dict, unique_prop: str) -> str:
    existing = find(c, obj, unique_prop, props[unique_prop])
    if existing:
        return existing
    r = c.post(f"/crm/v3/objects/{obj}", json={"properties": props})
    check(r)
    return r.json()["id"]


def associate(c: httpx.Client, from_obj: str, from_id: str, to_obj: str, to_id: str) -> None:
    r = c.put(f"/crm/v4/objects/{from_obj}/{from_id}/associations/default/{to_obj}/{to_id}")
    check(r)


def main() -> None:
    with client() as c:
        pipeline_id, stages = stage_ids(c)
        missing = sorted({t["stage"] for t in TICKETS if t["stage"].lower() not in stages})
        if missing:
            sys.exit(f"Ticket stages not found in pipeline: {missing}. Available: {sorted(stages)}")

        company_ids = []
        for co in COMPANIES:
            company_ids.append(create(c, "companies", co, "domain"))
            print(f"Company: {co['name']}")

        contact_ids = []
        for ct in CONTACTS:
            props = {k: v for k, v in ct.items() if k != "company"}
            cid = create(c, "contacts", props, "email")
            associate(c, "contacts", cid, "companies", company_ids[ct["company"]])
            contact_ids.append(cid)
            print(f"Contact: {ct['firstname']} {ct['lastname']}")

        for t in TICKETS:
            props = {
                "subject": t["subject"],
                "content": t["content"],
                "hs_ticket_priority": t["priority"],
                "hs_pipeline": pipeline_id,
                "hs_pipeline_stage": stages[t["stage"].lower()],
            }
            tid = create(c, "tickets", props, "subject")
            contact = CONTACTS[t["contact"]]
            associate(c, "tickets", tid, "contacts", contact_ids[t["contact"]])
            associate(c, "tickets", tid, "companies", company_ids[contact["company"]])
            print(f"Ticket: {t['subject']}")

        print(f"Done: {len(COMPANIES)} companies, {len(CONTACTS)} contacts, {len(TICKETS)} tickets")


if __name__ == "__main__":
    main()
