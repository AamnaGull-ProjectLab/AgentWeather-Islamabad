"""Build a self-contained view. Never put credentials into this export."""

import ast
import base64
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def source_map():
    source = (ROOT / "weather/agents.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    nodes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    snippets = []
    for names in [
        ["predict_node"],
        ["alerts", "alert_node"],
        ["generate", "report_node"],
        ["drift", "monitor_node"],
    ]:
        snippets.append(
            "\n\n".join(ast.get_source_segment(source, nodes[name]) for name in names)
        )
    return dict(
        snippets=snippets,
        wiring=source[source.index("    graph = StateGraph") :],
        source=source,
    )


def render(snapshot=None, *, historical=False):
    if snapshot is None:
        from snapshot import bundled
        snapshot = bundled()
    data = dict(snapshot) if snapshot else json.loads((ROOT / "example.json").read_bytes())
    data["code"] = source_map()
    data["replay"] = historical or snapshot is None
    ui = ROOT / "ui"
    template = (ui / "index.html").read_text(encoding="utf-8")
    photo = base64.b64encode((ui / "margalla.jpg").read_bytes()).decode()
    payload = json.dumps(data, allow_nan=False).replace("<", r"\u003c")
    return (
        template.replace("/*STYLE*/", (ui / "style.css").read_text(encoding="utf-8"))
        .replace("PHOTO_DATA", photo)
        .replace("/*SCRIPT*/", (ui / "view.js").read_text(encoding="utf-8"))
        .replace("PAYLOAD_DATA", payload)
    )


if __name__ == "__main__":
    Path("Islamabad_Dashboard.html").write_text(render(), encoding="utf8")
