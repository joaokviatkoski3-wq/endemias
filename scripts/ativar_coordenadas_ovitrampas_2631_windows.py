"""Ativa a sincronização de coordenadas de ovitrampas."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.ativar_interface_setores_windows import main

if __name__ == "__main__":
    raise SystemExit(main(origin="2.63.0", target="2.63.1",
                          marker="ativacao-coordenadas-ovitrampas2631", geo=True))
