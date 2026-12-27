"""
À lancer après « git add . » et avant « git commit » : python backend/check_secrets.py
Vérifie que rien de secret ne part sur GitHub : ni fichier interdit, ni valeur de ton fichier .env.
Les secrets trouvés ne sont jamais affichés, seulement le nom du fichier.
"""
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(r"(^|/)(\.env(?!\.example$)[^/]*|[^/]+\.env|\.history|venv|node_modules|outbox|production\.[^/]+|__pycache__|\.vercel)(/|$)")
SENSITIVE = ("SECRET", "PASSWORD", "TOKEN", "KEY")


def git(*args: str) -> bytes:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True)
    if result.returncode:
        sys.exit("ARRÊT : " + result.stderr.decode(errors="replace").strip())
    return result.stdout


def my_secrets() -> set[str]:
    found = set()
    env = ROOT / "backend" / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        name, _, value = line.partition("=")
        value = value.strip().strip("\"'")
        if "DATABASE_URL" in name:
            password = urlsplit(value).netloc.rpartition("@")[0].partition(":")[2]
            found |= {f":{password}@", f":{unquote(password)}@"} if password not in ("", "postgres") else set()  # « postgres » : valeur publique des tests
        elif any(word in name for word in SENSITIVE) and len(value) >= 8:
            found.add(value)
    return found


top = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
if top != ROOT:
    sys.exit(f"ARRÊT : le dépôt Git est dans {top}\nIl doit être dans {ROOT}. Envoie-moi ce message.")
files = [f for f in git("ls-files", "--cached", "-z").decode("utf-8").split("\0") if f]
if not files:
    sys.exit("Aucun fichier préparé : lance d'abord  git add .")
problems = [f"fichier interdit : {f}" for f in files if FORBIDDEN.search(f)]
secrets = [s.encode() for s in my_secrets()]
for f in files:
    content = git("show", f":{f}")
    if any(s in content for s in secrets):
        problems.append(f"contient un de tes secrets : {f}")

print(f"{len(files)} fichiers vérifiés.")
if problems:
    print("\n".join(problems[:20]))
    sys.exit("ARRÊT : ne fais pas de commit. Envoie-moi une capture.")
print("AUCUN SECRET : tu peux faire le commit.")
