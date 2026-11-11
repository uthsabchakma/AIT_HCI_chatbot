"""Rebuild Modelfile.advise_first and Modelfile.reflect_first from prompts/.

Run after editing any prompt:  python make_modelfiles.py
"""
from pathlib import Path

HERE = Path(__file__).parent
shared = (HERE / "prompts" / "shared.txt").read_text(encoding="utf-8").strip()
for cond in ("advise_first", "reflect_first"):
    specific = (HERE / "prompts" / f"{cond}.txt").read_text(encoding="utf-8").strip()
    text = (
        "FROM llama3.1:8b\nPARAMETER temperature 0.3\nPARAMETER seed 42\n"
        f'SYSTEM """\n{shared}\n\n{specific}\n"""\n'
    )
    (HERE / f"Modelfile.{cond}").write_text(text, encoding="utf-8")
    print("wrote", f"Modelfile.{cond}")
