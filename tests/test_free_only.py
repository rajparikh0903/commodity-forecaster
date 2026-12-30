"""The strict requirement: the whole project is 100% free.

Everything the project uses must be on the approved list in configs/free_only.yaml.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
APPROVED = yaml.safe_load((ROOT / "configs" / "free_only.yaml").read_text(encoding="utf-8"))

CODE = {".py", ".yaml", ".yml", ".ts", ".tsx", ".js", ".mjs", ".css", ".html", ".toml", ".example"}
OURS = re.compile(r"localhost|127\.0\.0\.1|.*\.(example|test)|approved\.test")   # never leaves the machine
MODEL = re.compile(r"\b(?:openai|groq|meta-llama|qwen|moonshotai|google|mistralai|anthropic|deepseek(?:-ai)?)/[\w.-]+"
                   r"|\b(?:gpt-[345o]|claude-[a-z0-9]|gemini-\d|llama-?\d|mixtral|whisper-)[\w.-]*", re.I)
PAID = [re.compile(p, re.I) for p in (
    r"\b(stripe|paypal|braintree|razorpay)\b", r"\b(sk|pk)_live_\w+", r"\bsk-[\w-]{20,}",
    r"\bgsk_[A-Za-z0-9]{20,}", r"\bhf_[A-Za-z0-9]{20,}", r"\bgh[pousr]_[A-Za-z0-9]{20,}", r"\bAKIA[A-Z0-9]{16}\b")]


def files(root):
    """The project's own code: no documents, no installed packages, no lists of packages."""
    skip = {"docs", "node_modules", "dist", ".git", ".venv", "venv", "mlruns", "data", "test-results"}
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if path.is_file() and not skip & set(parts) and path.name not in {"free_only.yaml", "test_free_only.py"} \
                and (path.suffix in CODE or path.name == "Dockerfile"):
            yield "/".join(parts), path.read_text(encoding="utf-8")


def requirements(root):
    for name in ("requirements.txt", "requirements-api.txt"):
        for line in (root / name).read_text(encoding="utf-8").splitlines():
            found = re.match(r"[A-Za-z0-9_.-]+", line.split("#")[0].strip())
            if found:
                yield found.group().lower()


def problems(root):
    """Everything in the project that is not approved, as sentences."""
    found = [f"package {name}" for name in requirements(root) if name not in APPROVED["python_packages"]]
    package = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    found += [f"frontend package {name}" for kind in ("dependencies", "devDependencies")
              for name in package.get(kind, {}) if name not in APPROVED["frontend_packages"]]

    for name, text in files(root):
        for host in re.findall(r"https?://([\w.-]+\w)", text):
            if host not in APPROVED["addresses"] and not OURS.fullmatch(host):
                found.append(f"address {host} in {name}")
        found += [f"AI model {model} in {name}" for model in MODEL.findall(text) if model not in APPROVED["ai_models"]]
        found += [f"billing code or a key in {name}" for pattern in PAID if pattern.search(text)]

    render = yaml.safe_load((root / "render.yaml").read_text(encoding="utf-8"))
    found += [f"Render {key}" for key in render if key != "services"]
    for service in render["services"]:
        name, static = service["name"], service.get("runtime") == "static"
        if service["type"] != "web" or {"disk", "scaling", "numInstances"} & set(service):
            found.append(f"a paid Render add-on for {name}")
        if service.get("plan") != (None if static else APPROVED["render_plan"]):
            found.append(f"Render plan {service.get('plan')} for {name}")
    if sum(service.get("runtime") != "static" for service in render["services"]) > 1:
        found.append("a second Render web service: the free hours are enough for one")

    for path in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            if job.get("runs-on") != APPROVED["github_runner"]:
                found.append(f"runner {job.get('runs-on')} in {path.name}")
            for step in job.get("steps", []):
                action = step.get("uses", "").split("@")[0]
                if action and action not in APPROVED["github_actions"]:
                    found.append(f"action {action} in {path.name}")
    return found


def test_everything_in_the_project_is_free():
    assert problems(ROOT) == []


def test_the_list_says_when_and_why():
    assert APPROVED["checked_on"]
    assert all(str(reason).strip() for reason in [*APPROVED["addresses"].values(), *APPROVED["services"].values(),
                                                  *APPROVED["python_packages"].values()])


@pytest.fixture(scope="module")
def copy(tmp_path_factory):
    """The project's files as Git knows them, so installed packages are left behind."""
    root = tmp_path_factory.mktemp("free") / "project"
    names = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True, check=True).stdout.splitlines()
    for name in names:
        if (ROOT / name).is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, root / name)
    assert problems(root) == []
    return root


@pytest.mark.parametrize("file, add, expected", [
    ("requirements.txt", "\nstripe>=1.0\n", "package stripe"),
    ("requirements-api.txt", "\nopenai==2.0\n", "package openai"),
    ("api/main.py", '\nURL = "https://api.paid-prices.com/v1"\n', "address api.paid-prices.com"),
    ("api/main.py", '\nMODEL = "openai/gpt-5"\n', "AI model openai/gpt-5"),
    ("api/main.py", '\nMODEL = "claude-opus"\n', "AI model claude-opus"),
    ("api/main.py", "\nimport stripe\n", "billing code"),
    ("render.yaml", "\ndatabases:\n  - name: extra\n", "Render databases"),
    ("render.yaml", "\n  - type: web\n    name: extra\n    plan: starter\n", "Render plan starter"),
    ("render.yaml", "\n  - type: web\n    name: extra\n    plan: free\n", "a second Render web service"),
    ("render.yaml", "\n  - type: worker\n    name: extra\n    plan: free\n", "a paid Render add-on"),
    (".github/workflows/tests.yml", "\n  big:\n    runs-on: ubuntu-latest-16-cores\n", "runner ubuntu-latest-16-cores"),
    (".github/workflows/tests.yml", "\n  other:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: paid/scan@v1\n",
     "action paid/scan"),
])
def test_something_paid_is_caught(copy, file, add, expected):
    before = (copy / file).read_text(encoding="utf-8")
    (copy / file).write_text(before + add, encoding="utf-8")
    try:
        assert any(expected in problem for problem in problems(copy))
    finally:
        (copy / file).write_text(before, encoding="utf-8")
