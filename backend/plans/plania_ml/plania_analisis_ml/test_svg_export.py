# test_svg_export.py
import numpy as np
from plans.plania_ml.plania_analisis_ml.segmentation_to_svg import segmentation_to_svg, create_svg_legend

def test_svg_export():
    """Probar la exportación SVG con datos de ejemplo"""
    print("🧪 Probando exportación SVG...")
    
    # Crear datos de ejemplo
    rooms_pred = np.random.randint(0, 12, (256, 256))
    icons_pred = np.random.randint(0, 11, (256, 256))
    
    # Probar exportación básica
    try:
        segmentation_to_svg(rooms_pred, icons_pred, "test_basic.svg")
        print("✅ Exportación básica funcionando")
    except Exception as e:
        print(f"❌ Error en exportación básica: {e}")
    
    # Probar leyenda
    try:
        create_svg_legend("test_legend.svg")
        print("✅ Leyenda SVG funcionando")
    except Exception as e:
        print(f"❌ Error en leyenda: {e}")

if __name__ == "__main__":
    test_svg_export()