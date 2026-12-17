import os, urllib.request, json

request = urllib.request.Request(
    "http://127.0.0.1:8000/health/ready/",
    headers={
        "Host": os.environ["VELUNO_HOSTS"].split(",")[0],
        "X-Forwarded-Proto": "https",
    },
)
with urllib.request.urlopen(request, timeout=4) as response:
    if json.load(response).get("ready") is not True:
        raise SystemExit(1)
