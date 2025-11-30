
import os
import sys
import django

# Configurar Django
sys.path.append('/app')  # Asegurar que el root del proyecto está en el path
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.settings')
django.setup()

from plans.plania_ml.plania_analisis_ml.export_predictions import main, SVGExporter

if __name__ == "__main__":
    # Ejecutar la función main de export_predictions
    # Asegúrate de que los paths en main() sean correctos o modifícalos aquí si es necesario
    print("Iniciando prueba de generación SVG...")
    try:
        # Modificar para usar export_type="rv"
        exporter = SVGExporter(
            model_path="checkpoints/model_best_val_loss_var.pth",
            data_folder="plans/plania_ml/data",
            data_file="test_final.txt"
        )
        exporter.export_multiple_samples(num_samples=3, export_type="rv")
        print("\n✅ Prueba finalizada. Revisa la carpeta 'svg_exports' y 'out_predictions'.")
    except Exception as e:
        print(f"\n❌ Error en la prueba: {e}")
