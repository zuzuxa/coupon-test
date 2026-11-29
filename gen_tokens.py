import requests
lines = []
for i in range(1, 201):
    uid = f"u{i:03d}"
    r = requests.post("http://127.0.0.1:8000/api/auth/login", json={"uid": uid})
    lines.append(f"{uid},tk_{uid}")
open("jmeter/users.csv", "w", encoding="utf-8").write("\n".join(lines))
print("written 200 tokens")