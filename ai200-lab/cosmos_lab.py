"""AI-200 Lab Session 01: Cosmos DB RUs, indexing, consistency, change feed.

Run from the ai200-lab folder:  python cosmos_lab.py <command>
Commands: seed, ru, writes, orderby, consistency, change, changefeed

Needs: $env:COSMOS_ENDPOINT = terraform output -raw cosmos_endpoint
Auth:  your az login (Entra). No keys anywhere.
"""
import os
import random
import sys
from datetime import datetime, timedelta, timezone

from azure.cosmos import CosmosClient, exceptions
from azure.identity import DefaultAzureCredential

ENDPOINT = os.environ.get("COSMOS_ENDPOINT")
if not ENDPOINT:
    sys.exit("Set COSMOS_ENDPOINT first:  $env:COSMOS_ENDPOINT = terraform output -raw cosmos_endpoint")

CRED = DefaultAzureCredential()
TENANTS = ["contoso", "fabrikam", "northwind"]
CATEGORIES = ["printer", "vpn", "email", "laptop", "password"]


def get_db(level=None):
    """level=None uses the account default consistency. A level here can only be the same or weaker."""
    if level:
        client = CosmosClient(ENDPOINT, credential=CRED, consistency_level=level)
    else:
        client = CosmosClient(ENDPOINT, credential=CRED)
    return client.get_database_client("helpdesk")


def charge(container):
    """RU cost of the last call, from the x-ms-request-charge response header."""
    return float(container.client_connection.last_response_headers.get("x-ms-request-charge", 0))


def make_ticket(tenant, n):
    created = datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(hours=n * 3)
    return {
        "id": f"{tenant}-{n:03d}",
        "tenantId": tenant,
        "category": random.choice(CATEGORIES),
        "priority": random.randint(1, 4),
        "status": "open",
        "createdAt": created.isoformat(),
        # Big nested object. Excluded from the index in the "tickets" container.
        "body": {
            "description": "User reports an issue after the latest update. " * 5,
            "steps": [f"Troubleshooting step {i}: checked setting {i} and logged result" for i in range(1, 21)],
            "device": {"os": "Windows 11", "model": f"Laptop-{n % 7}", "site": tenant.upper()},
        },
    }


def seed():
    random.seed(200)
    tickets = get_db().get_container_client("tickets")
    total = 0.0
    for tenant in TENANTS:
        for n in range(1, 21):
            tickets.upsert_item(make_ticket(tenant, n))
            total += charge(tickets)
    print(f"Seeded 60 tickets (3 tenants x 20). Total write cost: {total:.1f} RU")


def ru():
    tickets = get_db().get_container_client("tickets")
    rows = []

    tickets.read_item("contoso-005", partition_key="contoso")
    rows.append(("Point read (id + partition key)", charge(tickets)))

    list(tickets.query_items("SELECT * FROM c WHERE c.id = 'contoso-005'", partition_key="contoso"))
    rows.append(("Query by id, one partition", charge(tickets)))

    list(tickets.query_items("SELECT * FROM c WHERE c.category = 'vpn'", partition_key="contoso"))
    rows.append(("Filter on category, one partition", charge(tickets)))

    list(tickets.query_items("SELECT * FROM c WHERE c.category = 'vpn'", enable_cross_partition_query=True))
    rows.append(("Same filter, ALL partitions (fan-out)", charge(tickets)))

    list(tickets.query_items("SELECT c.id, c.priority FROM c WHERE c.category = 'vpn'", partition_key="contoso"))
    rows.append(("Same, but project 2 fields only", charge(tickets)))

    print(f"{'Operation':45} RU")
    for name, cost in rows:
        print(f"{name:45} {cost:.2f}")
    print("\nNote: a fan-out query's header shows the last page only; real cost grows with partitions.")


def writes():
    random.seed(7)
    db = get_db()
    tuned = db.get_container_client("tickets")
    full = db.get_container_client("tickets_full")
    doc = make_ticket("contoso", 900)
    tuned.upsert_item(doc)
    tuned_ru = charge(tuned)
    full.upsert_item(doc)
    full_ru = charge(full)
    print(f"Write same ticket, /body excluded from index : {tuned_ru:.2f} RU")
    print(f"Write same ticket, everything indexed        : {full_ru:.2f} RU")
    print("Fewer indexed paths = cheaper writes. Exclude what you never filter or sort on.")


def orderby():
    tickets = get_db().get_container_client("tickets")
    q = ("SELECT TOP 5 c.id, c.priority, c.createdAt FROM c WHERE c.tenantId = 'contoso' "
         "ORDER BY c.priority DESC, c.createdAt DESC")
    try:
        items = list(tickets.query_items(q, partition_key="contoso"))
        print(f"Worked, {charge(tickets):.2f} RU:")
        for it in items:
            print(f"  {it['id']}  priority {it['priority']}  {it['createdAt']}")
    except exceptions.CosmosHttpResponseError as e:
        print("FAILED (expected before the composite index exists):")
        print("  " + str(e.message).splitlines()[0][:300])


def consistency():
    for label, level in [("Account default", None), ("Client asks Session", "Session"),
                         ("Client asks Eventual", "Eventual"), ("Client asks Strong", "Strong")]:
        tickets = get_db(level).get_container_client("tickets")
        try:
            tickets.read_item("contoso-005", partition_key="contoso")
            print(f"{label:22} point read: {charge(tickets):.2f} RU")
        except Exception as e:  # asking for stronger than the account default is rejected
            print(f"{label:22} REJECTED: {str(e).splitlines()[0][:160]}")


def change():
    tickets = get_db().get_container_client("tickets")
    for tid, tenant in [("contoso-001", "contoso"), ("fabrikam-002", "fabrikam"), ("northwind-003", "northwind")]:
        doc = tickets.read_item(tid, partition_key=tenant)
        doc["status"] = "resolved"
        tickets.upsert_item(doc)
    doc = tickets.read_item("contoso-001", partition_key="contoso")
    doc["status"] = "closed"  # second update to the same ticket
    tickets.upsert_item(doc)
    tickets.delete_item("northwind-020", partition_key="northwind")
    print("Updated 3 tickets (contoso-001 twice) and deleted northwind-020.")


def changefeed():
    db = get_db()
    tickets = db.get_container_client("tickets")
    leases = db.get_container_client("leases")
    lease_id = "ticket-processor"
    try:
        token = leases.read_item(lease_id, partition_key=lease_id)["continuation"]
        print("Resuming from saved continuation token.")
        feed = tickets.query_items_change_feed(continuation=token)
    except exceptions.CosmosResourceNotFoundError:
        print("No bookmark yet. Reading the change feed from the beginning.")
        feed = tickets.query_items_change_feed(start_time="Beginning")

    count = 0
    for doc in feed:
        count += 1
        print(f"  changed: {doc['id']:15} status={doc.get('status')}")
    print(f"{count} change(s) read.")

    token = tickets.client_connection.last_response_headers.get("etag")
    leases.upsert_item({"id": lease_id, "continuation": token,
                        "savedAt": datetime.now(timezone.utc).isoformat()})
    print("Bookmark saved to the leases container.")


COMMANDS = {"seed": seed, "ru": ru, "writes": writes, "orderby": orderby,
            "consistency": consistency, "change": change, "changefeed": changefeed}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit("Usage: python cosmos_lab.py " + "|".join(COMMANDS))
    COMMANDS[sys.argv[1]]()