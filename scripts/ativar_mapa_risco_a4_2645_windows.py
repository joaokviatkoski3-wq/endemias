"""Ativa a folha A4 ampliada dos mapas de risco de ovitrampas."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.ativar_interface_setores_windows import main

if __name__ == "__main__":
    raise SystemExit(main(origin="2.64.4", target="2.64.5",
                          marker="ativacao-mapa-risco-a42645", geo=True))
