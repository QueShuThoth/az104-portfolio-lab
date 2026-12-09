"""AI-200 Lab Session 03: Azure Managed Redis for caching and vector search.

Run from the ai200-lab folder:  python redis_lab.py <command>
Commands: ping, cache, ttl, invalidate, vector, semcache, cleanup

Needs: $env:REDIS_HOST = terraform output -raw redis_host
Auth:  Microsoft Entra (your az login). Access keys are off on this cache.
"""
import os
import struct
import sys
import time

import redis
from redis_entraid.cred_provider import create_from_default_azure_credential

HOST = os.environ.get("REDIS_HOST")
if not HOST:
    sys.exit("Set REDIS_HOST first:  $env:REDIS_HOST = terraform output -raw redis_host")

CRED = create_from_default_azure_credential(("https://redis.azure.com/.default",),)
R = redis.Redis(host=HOST, port=10000, ssl=True, decode_responses=True, credential_provider=CRED, protocol=2)

# A pretend database. In real life this is Cosmos DB or Postgres, and it's slow and costs RUs.
FAKE_DB = {"contoso": {"open": 12, "critical": 2}, "fabrikam": {"open": 5, "critical": 0}}


def slow_db_lookup(tenant):
    time.sleep(0.8)  # pretend this is an expensive query
    return FAKE_DB[tenant]


def get_summary(tenant, ttl=30):
    """Cache-aside: try the cache, on a miss read the database and fill the cache with a TTL."""
    key = f"summary:{tenant}"
    cached = R.hgetall(key)
    if cached:
        return cached, "HIT"
    data = slow_db_lookup(tenant)
    R.hset(key, mapping=data)
    R.expire(key, ttl)
    return data, "MISS"


def timed(fn, *args):
    t = time.perf_counter()
    result = fn(*args)
    return result, (time.perf_counter() - t) * 1000


def ping():
    print("PING ->", R.ping())
    print("Keys in the database:", R.dbsize())


def cache():
    R.delete("summary:contoso")
    for i in range(3):
        (data, status), ms = timed(get_summary, "contoso")
        print(f"  call {i + 1}: {status:4}  {ms:7.1f} ms  {data}")
    print(f"  TTL left on summary:contoso: {R.ttl('summary:contoso')} s")


def ttl():
    R.set("otp:demo", "123456", ex=5)  # SET with EX: value and expiry in one command
    for _ in range(3):
        print(f"  otp:demo = {R.get('otp:demo')}   TTL {R.ttl('otp:demo')} s")
        time.sleep(2)
    time.sleep(1)
    print(f"  after 7 s: otp:demo = {R.get('otp:demo')}   TTL {R.ttl('otp:demo')} (-2 means gone)")
    R.set("config:demo", "on")
    print(f"  key with no expiry: TTL {R.ttl('config:demo')} (-1 means it never expires)")
    R.expire("config:demo", 60)
    print(f"  after EXPIRE 60: TTL {R.ttl('config:demo')}")
    R.persist("config:demo")
    print(f"  after PERSIST: TTL {R.ttl('config:demo')}")
    R.delete("config:demo")


def invalidate():
    print("1) Delete on write")
    get_summary("contoso")
    FAKE_DB["contoso"]["open"] = 13       # the database changes...
    R.delete("summary:contoso")           # ...so the write path deletes the cached copy
    (data, status), ms = timed(get_summary, "contoso")
    print(f"   next read: {status} {ms:.0f} ms, open = {data['open']} (fresh)")

    print("2) Versioned keys")
    version = R.incr("ver:fabrikam")      # bump the version on every write
    key = f"summary:fabrikam:v{version}"
    R.set(key, "cached report", ex=300)
    print(f"   readers now use {key}; older versions are never read again and expire by TTL")


def vec(*numbers):
    return struct.pack(f"{len(numbers)}f", *numbers)


# Tiny 4-number "embeddings": [printer, network, email, security]
KB = [
    ("kb:1", "Printer shows offline", "hardware", (0.9, 0.2, 0.0, 0.0)),
    ("kb:2", "Paper jam in tray 2", "hardware", (0.95, 0.0, 0.0, 0.0)),
    ("kb:3", "VPN drops every hour", "network", (0.0, 0.9, 0.0, 0.2)),
    ("kb:4", "Wi-Fi slow in conference room", "network", (0.1, 0.9, 0.0, 0.0)),
    ("kb:5", "Outlook keeps asking for password", "email", (0.0, 0.1, 0.9, 0.3)),
    ("kb:6", "Phishing email reported", "security", (0.0, 0.0, 0.5, 0.9)),
    ("kb:7", "Scanner to email not sending", "hardware", (0.6, 0.2, 0.6, 0.0)),
    ("kb:8", "MFA prompt not arriving", "security", (0.0, 0.2, 0.2, 0.9)),
]


def knn(query_vector, k=3, filter_expr="*"):
    q = f"{filter_expr}=>[KNN {k} @embedding $vec AS score]"
    res = R.execute_command("FT.SEARCH", "idx:kb", q, "PARAMS", 2, "vec", vec(*query_vector),
                            "SORTBY", "score", "RETURN", 3, "title", "category", "score", "DIALECT", 2)
    rows = []
    for i in range(1, len(res), 2):
        fields = dict(zip(res[i + 1][::2], res[i + 1][1::2]))
        rows.append((res[i], fields.get("title"), fields.get("category"), float(fields.get("score", 0))))
    return rows


def vector():
    try:
        R.execute_command("FT.DROPINDEX", "idx:kb", "DD")
    except redis.ResponseError:
        pass
    R.execute_command(
        "FT.CREATE", "idx:kb", "ON", "HASH", "PREFIX", 1, "kb:",
        "SCHEMA", "title", "TEXT", "category", "TAG",
        "embedding", "VECTOR", "HNSW", 6, "TYPE", "FLOAT32", "DIM", 4, "DISTANCE_METRIC", "COSINE")
    for key, title, category, v in KB:
        R.hset(key, mapping={"title": title, "category": category, "embedding": vec(*v)})
    time.sleep(1)  # let the index catch up
    question = (0.7, 0.3, 0.2, 0.0)  # "my printer won't connect to the network"
    print("Question: my printer won't connect to the network")
    print("  Top 3, no filter:")
    for key, title, cat, score in knn(question):
        print(f"    {score:.3f}  {title:36} [{cat}]")
    print("  Top 3, only category network (pre-filter):")
    for key, title, cat, score in knn(question, filter_expr="(@category:{network})"):
        print(f"    {score:.3f}  {title:36} [{cat}]")
    print("  (score is cosine DISTANCE: smaller = closer)")


def semcache():
    try:
        R.execute_command("FT.DROPINDEX", "idx:qcache", "DD")
    except redis.ResponseError:
        pass
    R.execute_command("FT.CREATE", "idx:qcache", "ON", "HASH", "PREFIX", 1, "qcache:",
                      "SCHEMA", "answer", "TEXT",
                      "embedding", "VECTOR", "HNSW", 6, "TYPE", "FLOAT32", "DIM", 4, "DISTANCE_METRIC", "COSINE")
    threshold = 0.05

    def ask(question, v):
        res = R.execute_command("FT.SEARCH", "idx:qcache", "*=>[KNN 1 @embedding $vec AS score]",
                                "PARAMS", 2, "vec", vec(*v), "RETURN", 2, "answer", "score", "DIALECT", 2)
        if res[0] and float(dict(zip(res[2][::2], res[2][1::2]))["score"]) < threshold:
            answer = dict(zip(res[2][::2], res[2][1::2]))["answer"]
            print(f"  CACHE HIT  '{question}' -> {answer}  (no model call, no tokens)")
            return
        answer = f"(model answer for: {question})"
        time.sleep(1.0)  # pretend the LLM call takes a second and costs tokens
        key = f"qcache:{abs(hash(question))}"
        R.hset(key, mapping={"answer": answer, "embedding": vec(*v)})
        R.expire(key, 3600)
        print(f"  CACHE MISS '{question}' -> called the model, stored the answer for 1 hour")

    ask("How do I reset my password?", (0.0, 0.1, 0.4, 0.9))
    time.sleep(1)
    ask("I forgot my password, how do I change it?", (0.0, 0.1, 0.42, 0.88))
    ask("The VPN won't connect", (0.0, 0.95, 0.0, 0.1))


def cleanup():
    for idx in ("idx:kb", "idx:qcache"):
        try:
            R.execute_command("FT.DROPINDEX", idx, "DD")
        except redis.ResponseError:
            pass
    for pattern in ("summary:*", "ver:*", "otp:*"):
        for key in R.scan_iter(pattern):
            R.delete(key)
    print("Indexes and demo keys removed. Keys left:", R.dbsize())


COMMANDS = {"ping": ping, "cache": cache, "ttl": ttl, "invalidate": invalidate,
            "vector": vector, "semcache": semcache, "cleanup": cleanup}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit("Usage: python redis_lab.py " + "|".join(COMMANDS))
    COMMANDS[sys.argv[1]]()