# scripts/prepare_data.py
import os, json, shutil
from pathlib import Path

DATA_ROOT = Path("data")  # ← MODIFICA AQUÍ si tu data está en otra carpeta
SPLITS = ["train", "val", "test"]  # ← MODIFICA si no usas test

TEMPLATE_JSON = {
    "archivo": "model_out.svg",
    "Pisos": [
        {
            "Piso": 1,
            "resumen": {},
            "clases_normalizadas": {}
        }
    ]
}

def ensure_terreno(sample_dir: Path):
    terreno = sample_dir / "terreno.svg"
    if terreno.exists():
        return
    # fallback: si existe model.svg úsalo; si no, usa model_out.svg
    candidates = [sample_dir / "model.svg", sample_dir / "model_out.svg"]
    for c in candidates:
        if c.exists():
            shutil.copyfile(c, terreno)
            print(f"[prepare] terreno.svg creado desde {c.name} -> {terreno}")
            return
    print(f"[prepare][WARN] No hay model.svg/model_out.svg para crear terreno.svg en {sample_dir}")

def ensure_model_json(sample_dir: Path):
    mj = sample_dir / "model.json"
    if mj.exists():
        return
    # crea uno mínimo (puedes rellenarlo luego con tu pipeline)
    with open(mj, "w", encoding="utf-8") as f:
        json.dump(TEMPLATE_JSON, f, ensure_ascii=False, indent=2)
    print(f"[prepare] model.json creado (plantilla) en {sample_dir}")

def ensure_structure(split_dir: Path):
    for d in sorted(split_dir.iterdir()):
        if not d.is_dir():
            continue
        ensure_terreno(d)
        ensure_model_json(d)
        # solo aviso si falta GT cuando es split de entrenamiento
        if split_dir.name in ("train", "val"):
            if not (d / "model_out.svg").exists():
                print(f"[prepare][WARN] Falta model_out.svg (GT) en {d}")

def main():
    for sp in SPLITS:
        p = DATA_ROOT / sp
        if p.exists():
            ensure_structure(p)
        else:
            print(f"[prepare][INFO] split '{sp}' no encontrado en {DATA_ROOT}")

if __name__ == "__main__":
    main()
